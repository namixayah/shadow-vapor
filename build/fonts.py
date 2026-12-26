"""Draws the two Kagezakura typefaces. Needs: pip install fonttools brotli shapely"""
import os
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts"))
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
import math
# ---- Text: single-stroke skeletons. "xy" pairs in 100-unit steps; a=-2, b=-1
# corner sets: which corners turn into a petal curve
T={
'A':"10 17 57 50|13 53",'B':"10 17 47 44|14 54 50 10/TR BR",'C':"57 17 10 50",'D':"10 17 57 50 10/TR BR",'E':"57 17 10 50|14 44/TL",'F':"57 17 10|14 44",
'G':"57 17 10 50 53 33",'H':"10 17|50 57|14 54",'I':"17 57|10 50|30 37",'J':"57 50 10 12",'K':"10 17|57 24 50|14 24",'L':"17 10 50/BL",'M':"10 17 57 50|37 33",
'N':"10 17 50 57/",'O':"10 17 57 50 10",'P':"10 17 57 53 13/TR",'Q':"10 17 57 50 10|30 3a 5a",'R':"10 17 57 53 13|33 50/TR",'S':"57 17 15 52 50 10",'T':"17 57|37 30",
'U':"17 10 50 57/BL BR",'V':"17 30 57",'W':"17 10 50 57|30 34",'X':"17 50|57 10",'Y':"17 14 54 57|34 30",'Z':"17 57 10 50/",
'0':"10 17 57 50 10|22 45/ALL",'1':"16 37 30|10 50/",'2':"17 57 54 14 10 50/TR",'3':"17 57 50 10|24 54/TR BR",'4':"17 13 53|57 50/",'5':"57 17 14 54 50 10/BR",
'6':"57 17 10 50 54 14",'7':"17 57 54 30/",'8':"10 14 54 50 10|24 27 47 44/",'9':"53 13 17 57 50 10",
'a':"15 55 50 10 13 53/TR",'b':"17 10 50 55 15",'c':"55 15 10 50",'d':"57 50 10 15 55/TL",'e':"50 10 15 55 53 13",'f':"57 27 20|15 45",'g':"50 10 15 55 5a 1a",
'h':"17 10|15 55 50/TR",'i':"15 35 30|10 50|36 37",'j':"25 45 4a 1a|46 47",'k':"17 10|55 22 50|12 22",'l':"17 37 30|10 50/",'m':"10 15 55 50|35 30/TR",'n':"10 15 55 50/TR",
'o':"10 15 55 50 10",'p':"1a 15 55 50 10/BR",'q':"5a 55 15 10 50/TL",'r':"10 15 55/TL",'s':"55 15 13 53 50 10",'t':"27 20 50|15 55/BL",'u':"15 10 50|55 50/BL",
'v':"15 30 55",'w':"15 10 50 55|30 33",'x':"15 50|55 10",'y':"15 10 50|55 5a 1a",'z':"15 55 10 50/",
'.':"30 31",',':"31 3b",':':"30 31|34 35",';':"31 3b|34 35",'!':"37 32|30 31",'?':"17 57 54 34 32|30 31/TR",'-':"13 53",'_':"1b 5b",'+':"13 53|31 35",'=':"12 52|14 54",
'/':"10 57",'\\':"17 50",'(':"47 27 20 40/ALL",')':"27 47 40 20/ALL",'[':"47 27 20 40/",']':"27 47 40 20/",'{':"57 37 30 50|13 33/",'}':"17 37 30 10|33 53/",
'<':"55 13 51",'>':"15 53 11",'\'':"35 37",'"':"25 27|45 47",'#':"20 27|40 47|12 52|15 55",'%':"10 57|16 17|50 51",'&':"50 15 17 47 45 12 10 30 53/TL",'*':"31 35|12 54|14 52",
'@':"50 10 17 57 52 32 35 55",'$':"57 17 15 52 50 10|38 3b",'^':"15 37 55",'~':"13 14 34 33 53 54/",'`':"27 35",'|':"37 3b",
'\u2190':"53 13|35 13 31",'\u2192':"13 53|35 53 31",'\u2212':"13 53",'\u00b0':"25 27 47 45 25",'\u2026':"10 11|30 31|50 51",'\u2019':"35 37",'\u2014':"03 63",'\u00d7':"12 54|14 52",'\u00b7':"33 34",
}
def P(t): 
    y={'a':-1.8,'b':-1}.get(t[1]); return (int(t[0])*100,(y if y is not None else int(t[1]))*100)
def kind(p,q,n):
    dx=[p[0]-q[0],n[0]-q[0]];dy=[p[1]-q[1],n[1]-q[1]]
    if not((dx[0]==0)^(dx[1]==0)) or not((dy[0]==0)^(dy[1]==0)): return None
    x=sum(dx);y=sum(dy)
    return ('T' if y<0 else 'B')+('L' if x>0 else 'R')
def rnd(pts,cs,r):
    ring=pts[0]==pts[-1]; q=pts[:-1] if ring else pts; o=[]
    for i,c in enumerate(q):
        if not ring and i in(0,len(q)-1): o.append(c);continue
        a,b=q[i-1],q[(i+1)%len(q)];k=kind(a,c,b)
        if k and('ALL' in cs or k in cs):
            la,lb=math.dist(a,c),math.dist(b,c);R=min(r,la*.48,lb*.48)
            s=[c[j]+(a[j]-c[j])/la*R for j in(0,1)];e=[c[j]+(b[j]-c[j])/lb*R for j in(0,1)]
            for t in range(9):
                t/=8;o.append(tuple((1-t)**2*s[j]+2*t*(1-t)*c[j]+t*t*e[j] for j in(0,1)))
        else:o.append(c)
    return o,ring
def text(spec,w):
    body,_,cs=spec.partition('/') if len(spec)>1 and spec.count('/') else (spec,'','DEF')
    cs=['TL','BR'] if cs=='DEF' else cs.split()
    out=[]
    for s in body.split('|'):
        pts=[P(t) for t in s.split()]
        pts=[(x,y+ (w/2 if y in(0,) else -w/2 if y in(700,500) else 0)) for x,y in pts]
        dot=len(pts)==2 and pts[0][0]==pts[1][0] and abs(pts[0][1]-pts[1][1])<=100
        if dot:
            x=pts[0][0];y0=min(p[1] for p in pts);y0=round(y0-(w/2 if y0<100 else 0));h=w*1.6
            out.append(Polygon([(x-h/2,y0),(x+h/2,y0),(x+h/2,y0+h*.6),(x+h*.1,y0+h),(x-h/2,y0+h)]));continue
        p,ring=rnd(pts,cs,190)
        if ring: 
            pg=Polygon(p); out.append(pg.buffer(w/2,join_style=2,mitre_limit=3).difference(pg.buffer(-w/2,join_style=2,mitre_limit=3)))
        else:
            # square the ends that finish on a corner so joins are clean
            out.append(LineString(p).buffer(w/2,cap_style=3 if False else 2,join_style=2,mitre_limit=3))
            for e,n in((p[0],p[1]),(p[-1],p[-2])):
                if e[1] in(w/2,700-w/2,500-w/2) and e[1]!=n[1] and abs(e[0]-n[0])<1:
                    out.append(box(e[0]-w/2,min(e[1],e[1]+(w/2 if e[1]>w else -w/2)),e[0]+w/2,max(e[1],e[1]+(w/2 if e[1]>w else -w/2))))
                if e[0] in(100,500) and abs(e[1]-n[1])<1: 
                    s=-1 if e[0]<n[0] else 1; out.append(box(min(e[0],e[0]+s*w/2),e[1]-w/2,max(e[0],e[0]+s*w/2),e[1]+w/2))
    return unary_union(out)
def ttg(geom):
    pen=TTGlyphPen(None)
    if geom is not None and not geom.is_empty:
        for pg in (geom.geoms if hasattr(geom,'geoms') else [geom]):
            if pg.geom_type!='Polygon' or pg.area<60: continue
            pg=pg.simplify(.6)
            from shapely.geometry.polygon import orient
            pg=orient(pg,-1)
            for ring in [pg.exterior,*pg.interiors]:
                c=[(round(x),round(y)) for x,y in ring.coords[:-1]]
                c=[p for i,p in enumerate(c) if p!=c[i-1]]
                if len(c)<3: continue
                pen.moveTo(c[0]);[pen.lineTo(p) for p in c[1:]];pen.closePath()
    return pen.glyph()
def build(fam,glyphs,mono,out):
    names=['.notdef','space']+[f'u{ord(c):04X}' for c in glyphs];cm={32:'space',160:'space'}
    G={'.notdef':ttg(box(80,0,520,700).difference(box(140,60,460,640))),'space':ttg(None)};M={'.notdef':(600,80),'space':(600 if mono else 380,0)}
    for c,(gm,adv) in glyphs.items():
        n=f'u{ord(c):04X}';G[n]=ttg(gm);cm[ord(c)]=n;M[n]=(adv,round(gm.bounds[0]))
        pass
    fb=FontBuilder(1000,isTTF=True);fb.setupGlyphOrder(names);fb.setupCharacterMap(cm);fb.setupGlyf(G)
    fb.setupHorizontalMetrics({n:(round(a),G[n].xMin if hasattr(G[n],'xMin') and G[n].numberOfContours else 0) for n,(a,_) in M.items()})
    fb.setupHorizontalHeader(ascent=900,descent=-260);fb.setupNameTable(dict(familyName=fam,styleName='Regular',uniqueFontIdentifier=fam+' 1.0',fullName=fam,psName=fam.replace(' ',''),version='Version 1.0'))
    fb.setupOS2(sTypoAscender=900,sTypoDescender=-260,usWinAscent=900,usWinDescent=260,sxHeight=500,sCapHeight=700,achVendID='SHDW');fb.setupPost(isFixedPitch=int(mono))
    if mono: fb.font['OS/2'].panose.bProportion=9
    fb.save(out+'.ttf')

from shapely.affinity import rotate, translate as mv
H=700;K=.577;SL=62
F=lambda x:[(x-30*K,-30),(x+730*K,730)]
B=lambda x:[(x-30*K,730),(x+730*K,-30)]
def leaf(x,y,h=250,w=150):  # sakura petal with a notched tip
    r=[]
    for a,c,b in(((0,0),(-w*.95,h*.45),(-w*.34,h)),((-w*.34,h),(-w*.1,h*.94),(0,h*.85)),((0,h*.85),(w*.1,h*.94),(w*.34,h)),((w*.34,h),(w*.95,h*.45),(0,0))):
        for t in range(9):
            t/=8;r.append(tuple((1-t)**2*a[j]+2*t*(1-t)*c[j]+t*t*b[j] for j in(0,1)))
    return mv(Polygon(r).buffer(0),x,y)
def slab(w,cor,cuts,notch=None,petals=None):
    c=95;p=[]
    p+=[(0,H-c),(c*K+20,H)] if 'a' in cor else [(0,H)]
    p+=[(w-c*K-20,H),(w,H-c)] if 'b' in cor else [(w,H)]
    p+=[(w,c),(w-c*K-20,0)] if 'c' in cor else [(w,0)]
    p+=[(c*K+20,0),(0,c)] if 'd' in cor else [(0,0)]
    t=Polygon(p)
    for q in cuts:
        ring=q[0]==q[-1]
        l=Polygon(q).exterior if ring else LineString(q)
        t=t.difference(l.buffer(SL/2,cap_style=2,join_style=2,mitre_limit=4))
    if notch:
        for x,e in notch:
            y=H+1 if e=='t' else -1;d=-1 if e=='t' else 1
            t=t.difference(Polygon([(x-80,y),(x,y+d*105),(x+80,y)]))
    if petals:
        x0,y0,x1,y1,xs=petals;t=t.difference(box(x0,y0,x1,y1))
        t=unary_union([t]+[leaf(x,max(y0,0)+18) for x in xs])
    return t
e=-30;W=1720;X=W+30
GL={
'A':(W,'ac',[F(300),[(502,350),(1330,350),(1549,e)]]),'B':(W,'bd',[[(e,350),(690,350),(910,730)],F(1200)]),'C':(W,'ad',[[(X,350),(640,350),(420,e)]],[(1180,'t')]),
'D':(W,'bc',[B(980),[(e,230),(1251,230)]]),'E':(W,'a',[F(260),[(531,470),(X,470)],[(393,230),(X,230)]]),'F':(W,'abd',[F(560),[(e,350),(762,350)]],[(1330,'b')]),
'G':(W,'bd',[[(e,480),(500,480),(794,e)],F(1080)]),'H':(W,'abcd',[F(380),B(940)]),'I':(860,'ac',[F(228)]),'J':(W,'ab',[[(X,390),(1010,390),(814,730)]],None,(1080,-1,W+1,330,(1260,1530))),
'K':(W,'bc',[[(690,730),(902,350),(690,e)],[(902,350),(X,350)]]),'L':(W,'acd',[[(290,730),(580,230),(X,230)]],[(1160,'t')]),'M':(W,'ab',[[(e,170),(430,170),(660,550),(890,170),(1290,170),(1510,550),(X,550)]]),
'N':(W,'bd',[B(380),B(900)]),'O':(W,'abcd',[[(330,350),(450,545),(1270,545),(1390,350),(1270,155),(450,155),(330,350)]]),'P':(W,'bc',[[(e,480),(980,480),(1274,e)]],[(420,'b')]),
'Q':(W,'ac',[F(620)],None,(1090,370,W+1,H+1,(1270,1540))),'R':(W,'ad',[[(e,350),(500,350),(720,730)],[(1000,e),(1220,350),(X,350)]]),'S':(W,'bd',[[(X,520),(1080,520),(690,180),(e,180)]]),
'T':(W,'cd',[[(e,470),(X,470)],[(560,e),(850,470)]]),'U':(W,'cd',[[(240,730),(520,230),(1200,230),(1480,730)]]),'V':(W,'ab',[[(410,730),(860,90),(1310,730)]],[(860,'t')]),
'W':(W,'abcd',[[(170,730),(450,230),(730,730)],[(990,730),(1270,230),(1550,730)]]),'X':(W,'',[F(658),B(658)]),'Y':(W,'abcd',[[(380,730),(610,350),(1110,350),(1340,730)],[(860,350),(860,e)]]),
'Z':(W,'ac',[[(e,540),(1060,540),(660,160),(X,160)]]),
}
N=1080
DG={'0':(N,'abcd',[[(230,350),(330,530),(750,530),(850,350),(750,170),(330,170),(230,350)]]),'1':(620,'bd',[F(110)]),'2':(N,'ac',[[(e,350),(N+30,350)]],[(540,'t')]),'3':(N,'bd',[[(e,467),(N+30,467)],[(e,233),(N+30,233)]]),
'4':(N,'ad',[[(e,250),(520,250),(797,730)]]),'5':(N,'bc',[[(N+30,450),(560,450),(283,e)]]),'6':(N,'abcd',[F(120),F(520)]),'7':(N,'ac',[B(120),B(520)]),'8':(N,'abcd',[F(338),B(338)]),'9':(N,'cd',[[(130,730),(540,110),(950,730)]])}
bl={}
for c,a in {**GL,**DG}.items():
    t=slab(*a);bl[c]=(mv(t,60),a[0]+120)
    if c.isalpha():  # alternates: turned half round, so each word can be cut two ways
        r=rotate(t,180,origin=(a[0]/2,H/2));bl[c.lower()]=(mv(r,60),a[0]+120)
bl.update({'.':(mv(leaf(0,0,330,200),160),320),'-':(box(60,310,560,390),620),'_':(box(60,0,900,90),960),':':(unary_union([mv(leaf(0,0,260,160),150),mv(leaf(0,0,260,160),150,400)]),300),'/':(Polygon([(60,0),(150,0),(554,700),(464,700)]),610),'>':(Polygon([(60,120),(260,350),(60,580),(220,580),(420,350),(220,120)]),480)})
build('Kagezakura Cut',bl,False,'Kagezakura-Cut')

# ---- Extra signs for the terminal, all in the private use area
mono={c:(text(s if c!='/' else s,88),600) for c,s in T.items()}
LO,HI,OV=-260,900,30  # a whole terminal cell, plus a little overlap to hide seams
def cell(p): return Polygon(p),600
mono['\ue0ba']=cell([(0,LO),(600+OV,LO),(600+OV,HI),(600,HI)])          # slab start, cut at the top left
mono['\ue0bc']=cell([(-OV,LO),(0,LO),(600,HI),(-OV,HI)])                # slab end, cut at the bottom right
mono['\ue0bd']=(LineString([(0,LO),(600,HI)]).buffer(30,cap_style=2),600)  # a thin cut
mono['\ue100']=(rotate(leaf(300,20,640,430),0),600)                       # petal
# Every tile of Kagezakura Cut, up to eight cells wide and two rows tall:
# U+E200 + 16 * letter + 8 * row + cell, with letters 0-25 for A-Z and 26-51 for a-z
from shapely.affinity import scale as sc
narrow=''
CH=HI-LO
for n,ch in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'):
    t,adv=bl[ch];k=2.8
    cells=8 if adv>1400 else 5
    if cells==5:narrow+=ch
    t=mv(sc(mv(t,-60),(cells*600-320)/(adv-120),k,origin=(0,0)),0,(2*CH-700*k)/2)  # from the bottom of row two
    for row in(0,1):
        for q in range(cells):
            y=CH*(1-row)
            part=t.intersection(box(q*600-(6 if q else 0),y-(90 if row==0 else 0),(q+1)*600+6,y+CH+(90 if row else 0)))
            mono[chr(0xE200+16*n+8*row+q)]=(mv(part,-600*q,LO-y),600)
print('narrow tiles:',narrow or 'none',{bl[c][1] for c in bl})
build('Kagezakura Mono',mono,True,'Kagezakura-Mono')
print(len(mono),len(bl))
