"""Check recorded media and stage its finalized audio for ElevenLabs."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

def probe(file):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'stream=index,codec_type,codec_name,width,height,sample_rate,channels:format=duration,size','-of','json',str(file)]))

def sample(file, offset, frame=None):
    if offset < 0: raise ValueError('Offset must be nonnegative.')
    command=['ffmpeg','-nostdin','-hide_banner','-ss',str(offset),'-i',str(file)]
    run=subprocess.run(command+['-t','8','-map','0:v:0','-map','0:a:0','-vf',
        'fps=1,scale=160:90,signalstats,metadata=print:key=lavfi.signalstats.YMAX',
        '-af','volumedetect','-f','null','-'],capture_output=True,text=True,check=True,timeout=45)
    luma=re.findall(r'lavfi.signalstats.YMAX=([\d.]+)',run.stderr)
    peaks=re.findall(r'max_volume: ([-\d.]+) dB',run.stderr)
    if not luma or not peaks:raise ValueError('No decoded video/audio sample at this offset.')
    if frame:
        subprocess.run(command+['-loglevel','error','-n','-frames:v','1','-vf','scale=960:-2',str(frame)],check=True)
    return {'offset_seconds':offset,'size_bytes':file.stat().st_size,'picture_luma_max':max(map(float,luma)),'audio_peak_dbfs':float(peaks[-1])}

def extract(file,destination):
    info=probe(file)
    if float(info['format'].get('duration',0))<=0: raise ValueError('No finalized duration. Verify OBS has stopped first.')
    audio=next(s for s in info['streams'] if s['codec_type']=='audio')
    command=['ffmpeg','-nostdin','-loglevel','error','-y','-i',str(file),'-map','0:a:0','-vn']
    command+=['-c:a','copy'] if audio['codec_name']=='aac' else ['-c:a','aac','-b:a','128k']
    if destination.suffix.lower()!='.m4a':raise ValueError('Use an .m4a destination.')
    if destination.exists():raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        temp=Path(work)/'audio.m4a'
        subprocess.run(command+[str(temp)],check=True)
        extracted=probe(temp)
        if abs(float(extracted['format']['duration'])-float(info['format']['duration']))>3:
            raise ValueError('Extracted audio duration differs by more than three seconds. Inspect before upload.')
        os.link(temp,destination)
    return extracted

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    for key in ('probe','sample','extract'):
        p=sub.add_parser(key);p.add_argument('file',type=Path)
        if key=='sample':
            p.add_argument('--at',type=float,required=True);p.add_argument('--frame',type=Path)
        if key=='extract':
            p.add_argument('destination', nargs='?', type=Path,
                           help='Defaults to <video-stem>.m4a beside the source video.')
    args=parser.parse_args()
    if args.action=='probe':result=probe(args.file)
    elif args.action=='sample':result=sample(args.file,args.at,args.frame)
    else:result=extract(args.file, args.destination or args.file.with_suffix('.m4a'))
    print(json.dumps(result,indent=2))
