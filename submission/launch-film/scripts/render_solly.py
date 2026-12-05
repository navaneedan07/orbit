"""Render the Solly outcome demo and launch film from browser footage and API evidence."""
from pathlib import Path
import argparse
import json
import math
import shutil
import subprocess
import wave
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
W, H, FPS = 1280, 720, 24
INK = "#eff5ff"
MINT = "#83f7bf"
MUTED = "#a5bad0"
DARK = "#0b1726"
FONT = Path("C:/Windows/Fonts")
FF = shutil.which("ffmpeg")
FLAGS = ["-hide_banner", "-loglevel", "error", "-y"]

@lru_cache(None)
def font(size, weight="regular"):
    return ImageFont.truetype(str(FONT / {"regular":"segoeui.ttf","bold":"segoeuib.ttf","mono":"consola.ttf","serif":"georgia.ttf"}[weight]), size)

def label(d, xy, words, size, color=INK, weight="regular"):
    d.text(xy, words, font=font(size,weight), fill=color, anchor="lt")

def field():
    y,x=np.mgrid[:H,:W]
    glow=np.exp(-((x-960)/440)**2-((y-345)/345)**2)
    tint=np.exp(-((x-320)/640)**2-((y-640)/430)**2)
    rgb=np.stack([6+14*glow+3*tint,14+28*glow+5*tint,25+32*glow+8*tint],axis=-1)
    return Image.fromarray(rgb.astype("uint8"))

BASE=field()

def orbit_scene(im,t,hero=False):
    d=ImageDraw.Draw(im)
    cx,cy=914,358
    tilt=.52+.13*math.sin(t*.5)
    def project(x,y,z):
        z1=y*math.sin(tilt)+z*math.cos(tilt)
        scale=840/(870-z1)
        return (cx+x*scale,cy+(y*math.cos(tilt)-z*math.sin(tilt))*scale)
    for j in range(3):
        ring=[]
        for i in range(121):
            a=math.tau*i/120
            ring.append(project((154+29*j)*math.cos(a),52*j-55,(154+29*j)*math.sin(a)))
        d.line(ring,fill=["#254253","#2d5262","#315c6b"][j],width=1)
        a=t*.5+j*2
        u,v=project((154+29*j)*math.cos(a),52*j-55,(154+29*j)*math.sin(a))
        d.ellipse((u-4,v-4,u+4,v+4),fill=MINT)
    if hero:return
    faces=[]
    # Three beveled glass plates converge on a common vertical axis.
    for layer,(side,dye) in enumerate([(164,(63,145,246)),(143,(83,200,204)),(115,(113,243,176))]):
        angle=.6+t*.22
        cy0=(layer-1)*(58+16*math.cos(t*.66))
        corners=[(-side,-side+12),(-side+12,-side),(side-12,-side),(side,-side+12),(side,side-12),(side-12,side),(-side+12,side),(-side,side-12)]
        def vert(x,z,height):
            return (x*math.cos(angle)-z*math.sin(angle),cy0+height,x*math.sin(angle)+z*math.cos(angle))
        top=[vert(x,z,-9) for x,z in corners];bt=[vert(x,z,9) for x,z in corners]
        for k in range(8):
            face=[top[k],top[(k+1)%8],bt[(k+1)%8],bt[k]]
            faces.append((sum(v[2]+v[1]*.6 for v in face)/4,face,tuple(int(c*(.24+.16*(k%3))) for c in dye),dye))
        faces.append((cy0*.6,top,tuple(int(c*.62) for c in dye),tuple(min(255,int(c*1.13)) for c in dye)))
    for _,v,fill,edge in sorted(faces,key=lambda f:f[0]):
        pts=[project(*p) for p in v]; d.polygon(pts,fill=fill);d.line(pts+[pts[0]],fill=edge,width=2)

def product_card(im,poster,t):
    orbit_scene(im,t,True)
    ang=.18*math.sin(t*.5)+.18; wob=.04*math.cos(t*.42)
    pts=[]
    for x,y in [(-282,-170),(282,-170),(282,170),(-282,170)]:
        z=-x*math.sin(ang)+y*wob; perspective=760/(760-z)
        pts.append((923+x*math.cos(ang)*perspective,349+(y+math.sin(t*.65)*6)*perspective))
    d=ImageDraw.Draw(im)
    for n in range(9,0,-2):
        d.polygon([(x+n,y+n) for x,y in pts],fill=(19+n*3,49+n*4,57+n*5))
    # Inverse projective texture mapping from screen corners to source pixels.
    xy=[(0,0),(poster.width,0),(poster.width,poster.height),(0,poster.height)]
    mat=[];b=[]
    for (x,y),(u,v) in zip(pts,xy):
        mat.extend([[x,y,1,0,0,0,-u*x,-u*y],[0,0,0,x,y,1,-v*x,-v*y]]);b.extend([u,v])
    coeff=np.linalg.solve(np.asarray(mat),b)
    tex=poster.transform((W,H),Image.Transform.PERSPECTIVE,coeff,Image.Resampling.BILINEAR)
    mask=Image.new("L",(W,H));ImageDraw.Draw(mask).polygon(pts,fill=255)
    im.paste(tex,(0,0),mask);d.line(pts+[pts[0]],fill="#b9d9cd",width=2)

def scenes(launch):
    opening = ("hero","ENGINEERING INTELLIGENCE","ORBIT Forge","Which team of models gives this project the best chance of finishing?","Orbit Forge turns measured engineering results into a delivery decision. Here is how it chose between three plans for eight tasks.")
    verify = ("harbor","ORBIT  /  VERIFICATION","First, establish what a working solution looks like.","","In Orbit’s reference benchmarks, the solution earns a passing reward and the unchanged baseline earns zero. That gives the team a meaningful test of whether a model actually solved the task.")
    models = ("models","ORBIT  /  MODEL INTELLIGENCE","Combine results across model trials.","","Orbit compares model trials on task completion, regression rate, and cost per successful task. The same model can lead on one type of work and fall behind on another.")
    analyze = ("analysis","ORBIT  /  REPOSITORY INTELLIGENCE","Ground the plan in the project.","","For this run, Solly is the input repository. Orbit indexed sixty-four files at this commit and decomposed the proposed work into eight tasks.")
    budget = ("budget","ORBIT  /  BUDGET OPTIMIZER","Compare feasible ways to deliver.","","Orbit uses model evidence to compare quality, balanced, and budget plans under the same twenty-five-hundred-rupee cap. It also reserves funds for verification.")
    compare = ("compare","ORBIT  /  SCENARIO OUTPUT","What does the extra cost buy?","","The quality plan projects seventy percent completion versus fourteen percent for the budget plan. The difference in projected model cost is less than one US cent.")
    close = ("decision","ORBIT FORGE  /  PLANNING RESULT","Choose for delivery.","Quality plan   ·   70.2% estimated completion","With completion as the priority, the quality plan is the strongest candidate for approval. This is Orbit’s planning output. The eight tasks are still pending.")
    if launch:
        return [opening, ("harbor","ORBIT  /  VERIFIED RESULTS","Give every model the same test.","","Orbit checks real solutions against a baseline, then uses benchmark results to inform the next project."), compare, close]
    return [opening, verify, models, analyze, budget, compare, close]

def speak(work,seq):
    voice_file=work/"lines.json"
    voice_file.write_text(json.dumps([s[-1] for s in seq]),encoding="utf-8")
    cmd="""Add-Type -AssemblyName System.Speech
$v=New-Object System.Speech.Synthesis.SpeechSynthesizer
$v.Rate=1
$i=0
foreach($line in (Get-Content -Raw -Encoding UTF8 lines.json | ConvertFrom-Json)){
 $v.SetOutputToWaveFile((Join-Path (Get-Location) ("vo"+$i+".wav")))
 $v.Speak($line)
 $v.SetOutputToNull()
 $i++
}
$v.Dispose()"""
    subprocess.run(["powershell.exe","-NoProfile","-Command",cmd],cwd=work,check=True)

def read_frames(path,offset,duration,n,kind):
    width,height=1088,562
    crop={"harbor":"crop=1510:838:355:70","models":"crop=1510:838:355:70","analysis":"crop=1110:630:258:62","budget":"crop=1110:630:258:160"}[kind]
    cmd=[FF,*FLAGS,"-ss",str(max(0,offset)),"-t",str(duration),"-i",str(path),"-an","-vf",
         f"{crop},setpts={n/FPS/duration:.7f}*PTS,fps={FPS},scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x0c1927,tpad=stop_mode=clone:stop_duration=2","-f","rawvideo","-pix_fmt","rgb24","pipe:1"]
    proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        for _ in range(n):
            raw=proc.stdout.read(width*height*3)
            if len(raw)!=width*height*3:break
            yield Image.frombytes("RGB",(width,height),raw)
    finally:
        proc.stdout.close();proc.terminate();proc.wait()

def wrap(d,xy,text,width,size,color=MUTED):
    x,y=xy;line=""
    for word in text.split():
        new=(line+" "+word).strip()
        if d.textlength(new,font=font(size))>width and line:
            label(d,(x,y),line,size,color);y+=int(size*1.48);line=word
        else:line=new
    if line:label(d,(x,y),line,size,color)

def render(assets,launch):
    seq=scenes(launch)
    work=ROOT/"submission"/"launch-film"/"renders"/("solly-launch" if launch else "solly-demo")
    work.mkdir(parents=True,exist_ok=True)
    speak(work,seq)
    evidence=json.loads((ROOT/"submission/solly-demo-evidence.json").read_text())
    marks=json.loads((assets/"marks.json").read_text())
    archive=ROOT/"submission"/"video"/"_hackathon_demo_v3"
    clip_paths = {"harbor":archive/"raw_s04_harbor.webm", "models":archive/"raw_s05_model_intel.webm"}
    overview=work/"overview.png"
    subprocess.run([FF,*FLAGS,"-ss","42","-i",str(archive/"raw_s01_overview.webm"),"-frames:v","1","-vf","crop=1480:890:380:65,scale=800:-1",str(overview)],check=True)
    product=Image.open(overview).convert("RGB")
    items=[];subs=[];elapsed=0
    for j,(kind,kicker,title,sub,vo) in enumerate(seq):
        wav=work/f"vo{j}.wav"
        with wave.open(str(wav)) as af: seconds=af.getnframes()/af.getframerate()
        n=math.ceil((seconds+1.05)*FPS);dur=n/FPS
        dest=work/f"{j:02}.mp4";items.append(dest)
        proc=subprocess.Popen([FF,*FLAGS,"-f","rawvideo","-pix_fmt","rgb24","-s",f"{W}x{H}","-r",str(FPS),"-i","pipe:0","-i",str(wav),"-af","adelay=280:all=1,apad","-t",str(dur),"-c:v","libx264","-threads","3","-preset","veryfast","-crf","17","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-ar","48000",str(dest)],stdin=subprocess.PIPE)
        footage=kind in ("harbor","models","analysis","budget")
        if footage:
            # Retain the whole interaction, or hold the final recorded view for the narration.
            start=42 if kind in clip_paths else marks[kind]
            span=6 if kind in clip_paths else (2.1 if kind=="analysis" else 3.3)
            frames=read_frames(clip_paths.get(kind,assets/"capture.webm"),start,span,n,kind)
            last=None
        for f in range(n):
            t=f/FPS;im=BASE.copy();d=ImageDraw.Draw(im)
            label(d,(54,33),"ORBIT   /   FORGE",20,INK,"bold")
            label(d,(920,38),"PRODUCT FILM" if launch else "PRODUCT DEMONSTRATION",15,MUTED,"mono")
            d.line((54,75,1226,75),fill="#304253")
            if footage:
                fr=next(frames,None)
                if fr is not None:last=fr
                if last is None:raise RuntimeError("No recorded browser frame for "+kind)
                im.paste(last,(96,85))
                d.rectangle((0,625,W,H),fill=DARK);label(d,(55,642),kicker,14,MINT,"mono");label(d,(55,666),title,31,INK,"bold")
            elif kind=="compare":
                label(d,(54,123),kicker,17,MINT,"mono");label(d,(54,171),title,63,INK,"bold")
                label(d,(60,278),"PLAN",16,MUTED,"mono");label(d,(370,278),"EST. COMPLETION",16,MUTED,"mono");label(d,(946,278),"PROJECTED COST",16,MUTED,"mono")
                for k,s in enumerate(evidence["scenarios"]):
                    y=345+82*k;prob=s["expected_completion_prob"];color=MINT if k==0 else "#91b6dc"
                    label(d,(60,y),s["scenario_type"].replace("_optimized","").title(),30,INK)
                    d.rounded_rectangle((370,y+6,719,y+23),8,fill="#233445")
                    d.rounded_rectangle((370,y+6,371+348*prob*min(1,(t+.1)*1.5),y+23),8,fill=color)
                    label(d,(754,y),f"{prob:.1%}",26,color,"mono");label(d,(945,y),f"${s['projected_cost_usd']:.4f}",27,INK,"mono")
                label(d,(60,600),"₹2,500 CAP     /     8 PLANNED TASKS     /     ESTIMATES IN USD",18,MUTED,"mono")
            else:
                if kind=="hero":product_card(im,product,t+.5*j)
                else:orbit_scene(im,t)
                label(d,(54,170),kicker,16,MINT,"mono")
                label(d,(50,229),title,62,INK,"bold")
                wrap(d,(56,337),sub,520,28)
                label(d,(56,544),"VERIFICATION     /     MODEL EVIDENCE     /     PLANNING",15,MUTED,"mono")
            d.rectangle((0,H-4,W,H),fill="#192c3f");d.rectangle((0,H-4,W*(j+(f+1)/n)/len(seq),H),fill=MINT)
            if f<6 and j:im=Image.blend(BASE,im,.4+.6*f/6)
            proc.stdin.write(im.tobytes())
        if footage:frames.close()
        proc.stdin.close()
        if proc.wait():raise RuntimeError("Encoding failed")
        subs.append((elapsed+.28,elapsed+seconds+.28,vo));elapsed+=dur
    def stamp(x):
        n=round(x*1000);return f"{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}"
    srt=work/"captions.srt";srt.write_text("\n\n".join(f"{i+1}\n{stamp(a)} --> {stamp(b)}\n{s}" for i,(a,b,s) in enumerate(subs))+"\n",encoding="utf8")
    listing=work/"cuts.txt";listing.write_text("".join("file '"+p.name+"'\n" for p in items))
    name="orbit_forge_launch_film.mp4" if launch else "orbit_forge_demo_final.mp4"
    out=work/name
    subprocess.run([FF,*FLAGS,"-f","concat","-safe","0","-i",str(listing),"-i",str(srt),"-map","0:v","-map","0:a","-map","1","-c","copy","-c:s","mov_text","-metadata:s:s:0","language=eng","-movflags","+faststart",str(out)],check=True)
    print(out,elapsed,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("assets",type=Path);p.add_argument("--launch",action="store_true")
    args=p.parse_args();render(args.assets.resolve(),args.launch)
