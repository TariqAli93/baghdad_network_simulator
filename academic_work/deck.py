from pptx import Presentation
from pptx.util import Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN,MSO_ANCHOR,MSO_AUTO_SIZE
from pathlib import Path
import csv
d=Path(__file__).parent;o=d/'Results'
p=Presentation(d/'template.pptx')
blue='153F69'; ink='142337';teal='006879'
def write(s,x,y,w,h,text,size=18,bold=False,col=ink,align='left',shape=None,font='Times New Roman'):
 q=shape if shape is not None else s.shapes.add_textbox(Pt(x),Pt(y),Pt(w),Pt(h))
 q.left,q.top,q.width,q.height=map(Pt,(x,y,w,h))
 t=q.text_frame;t.clear();t.word_wrap=True;t.auto_size=MSO_AUTO_SIZE.NONE;t.vertical_anchor=MSO_ANCHOR.MIDDLE;t.margin_top=t.margin_bottom=t.margin_left=t.margin_right=0
 t._txBody.bodyPr.set('rtlCol','0')
 for i,line in enumerate(text.split('\n')):
  a=t.add_paragraph() if i else t.paragraphs[0];a.clear();a.alignment={'left':PP_ALIGN.LEFT,'center':PP_ALIGN.CENTER,'right':PP_ALIGN.RIGHT}[align];a.space_before=a.space_after=Pt(0);a.line_spacing=Pt(size*1.15)
  pr=a._p.get_or_add_pPr();pr.set('rtl','0');pr.set('marL','0');pr.set('indent','0')
  r=a.add_run();r.text=line;f=r.font;f.name=font;f.size=Pt(size);f.bold=bold;f.color.rgb=RGBColor.from_string(col)
 return q
s=p.slides[0]
title='Coverage and Data Rate of 4G, 5G and Candidate 6G in Baghdad\nRay-Tracing Study and 6G Roadmap for Iraq'
write(s,43,135,634,89,title,20,True,ink,'center',s.shapes[4])
titles=['Outline','Introduction','Objective','Main Problem of the Project','Suggestion to Solve the Problem','Simulation and Results','Conclusion','Future Work','References']
for i,t in enumerate(titles,1):
 s=p.slides[i];q=s.shapes[0];w=max(310,len(t)*16)
 write(s,(720-w)/2,23,w,51,t,29,False,'000000','center',q)
 q=s.shapes[1];q._element.getparent().remove(q._element)
for i,t in enumerate(titles[1:]):write(p.slides[1],76,94+i*50,590,39,f'{i+1}.  {t}',23)
def body(i,paras):
 s=p.slides[i-1]
 for k,(a,b) in enumerate(paras):
  y=96+k*105
  write(s,50,y,628,26,a,20,True,blue)
  write(s,50,y+27,625,61,b,18)
body(3,[
('From LTE to candidate 6G bands','LTE and 5G NR use different channel widths. The 8 and 15 GHz cases explore future systems under the IMT-2030 framework [1].'),
('Frequency and propagation','At a fixed distance and antenna gain, free-space loss increases with frequency. Buildings also change which paths reach a receiver [2].'),
('Bandwidth and data rate','A wider channel can carry more data, but it also collects more thermal noise. The achievable rate depends on both bandwidth and SINR.'),
('The Baghdad study area','Tahrir Square and Bab Al-Sharqi combine open space with dense blocks. Their mapped footprints allow comparison on the same streets [3], [4].')])
body(4,[
('Compare five outdoor scenarios','Use the same rooftop to compare LTE at 1.8 GHz, 5G at 3.5 and 28 GHz, and candidate 6G at 8 and 15 GHz.'),
('Quantify performance across locations','Calculate received power, SINR, spectral efficiency and the median and fifth percentile of the theoretical rate across outdoor cells.'),
('Estimate site requirements','Find the smallest tested site count that covers at least 95% of outdoor cells at a signal-to-interference-plus-noise ratio (SINR) of −10 dB.'),
('Test infrastructure reuse','Compare the locations selected for 5G with independently selected candidate 6G sites. Identify uncovered cells under each plan.')])
body(5,[
('Buildings obstruct direct paths','Walls block direct rays. Reflections from façades and diffraction around edges can deliver energy to otherwise shadowed streets [2], [5].'),
('Wider channels change the link budget','The scenarios share a fixed sector power. Increasing bandwidth spreads that power across more spectrum and raises receiver noise.'),
('More sites can increase interference','An additional sector may strengthen the best signal while other sectors transmit on the same channel. SINR can therefore fall.'),
('A coverage target leaves uncertainty','A low SINR threshold may conceal differences between bands. Passing it alone cannot establish capacity or the need for new 6G sites.')])
s=p.slides[5]
for i,(a,b) in enumerate([
('Build the 3D district','Combine mapped footprints [3], [4] with recorded and synthetic heights. Place three sectors per roof and receivers at 1.5 m.'),
('Trace radio paths','Trace direct rays, specular reflections and diffraction on a 25 m grid. Include clear-sky gas loss in the link budget [5], [6].'),
('Calculate SINR','Select the strongest sector. Sum all other sector powers and thermal noise in watts to obtain interference plus noise.'),
('Estimate the rate','Compute the full-channel Shannon bound C = B log₂(1 + SINR), with bandwidth B in Hz and SINR in linear units.'),
('Select rooftops','Recalculate interference after each addition. Compare the selected sites with the two 5G reuse plans.')]):
 y=97+85*i
 write(s,35,y,193,56,a,18,True,blue,'center')
 if i<4:write(s,35,y+55,193,26,'↓',21,True,teal,'center',font='Arial')
 write(s,240,y-5,444,68,b,16.5)
s=p.slides[6]
rows=list(csv.DictReader(open(o/'Experiment_Results.csv')))
rr=[r for r in rows if r['case']=='plan' and r['threshold_dB']=='-10']
assert len(rr)==5 and all(r['roofs']=='1' for r in rr)
write(s,27,90,666,30,'One rooftop met the 95% target in all five scenarios',22,True,blue,'center')
write(s,27,124,666,26,'Preliminary simulation with synthetic heights and 405 outdoor cells at full load',16,False,ink,'center')
s.shapes.add_picture(str(o/'Figures/28GHz.png'),Pt(24),Pt(171),Pt(219),Pt(219))
write(s,19,390,230,22,'28 GHz coverage, 1 km × 1 km',14,True,blue,'center')
write(s,20,414,230,46,'Teal ≥ −10 dB    Orange < −10 dB\nGrey excluded    Star marks site',12.5,False,ink,'center')
write(s,15,462,240,30,'North up. Footprints [3], [4].',12,False,ink,'center')
cols=[(252,90),(344,73),(419,78),(499,98),(599,93)]
def row(y,vals,b=False):
 for j,((x,w),v) in enumerate(zip(cols,vals)):write(s,x,y,w,36,v,14 if b else 16,b,blue if b else ink,'center')
row(164,['Band\n(GHz)','Width\n(MHz)','Covered\n(%)','Median\n(Mbit/s)','P5\n(Mbit/s)'],True)
for i,(a,t) in enumerate(zip(rr,['LTE','NR','NR','6G*','6G*'])):
 row(207+i*35,[f"{t} {float(a['GHz']):g}",str(int(float(a['MHz']))),f"{float(a['coverage_pct']):.2f}",f"{float(a['Mbps']):,.1f}",f"{float(a['Mbps_p05']):.1f}"])
write(s,257,387,437,57,'* Candidate 6G. Rates are Shannon upper bounds for one user. P5 is the fifth percentile across outdoor cells.',15)
write(s,257,450,437,60,'The planner tested seven rooftops. At 28 GHz, four cells fell below −10 dB. At 0 dB, coverage fell to 94.81%.',15,True,blue)
body(8,[
('The coverage threshold matters','At −10 dB, one site covered 100% of sampled cells at 1.8 and 3.5 GHz and 99.01% at 28 GHz. At 0 dB, the 28 GHz plan missed the target.'),
('Wider channels supported higher theoretical rates','At equal 400 MHz bandwidth, the median bound fell from 2,304 Mbit/s at 8 GHz to 1,783 Mbit/s at 28 GHz as received power declined.'),
('Interference limited the benefit of more sites','At 3.5 GHz, increasing density from one to seven sites per km² reduced median SINR from 17.96 to 3.01 dB. Coverage remained at 100%.'),
('Reuse merits field testing in Baghdad','Both 5G plans chose the same roof as the 8 and 15 GHz plans. Reuse left one and three cells uncovered, respectively. Actual site needs remain uncertain.')])
body(9,[
('Survey the district','Measure roof heights and verify antenna locations. Collect outdoor received power and SINR along routes through open and obstructed streets.'),
('Refine propagation estimates','Check convergence on a finer grid. Measure façade losses and compare outdoor predictions with indoor measurements at several floor levels.'),
('Model network capacity','Evaluate antenna arrays, beamforming and interference coordination. Estimate user rates with traffic demand, scheduling and resource sharing.'),
('Develop an evidence-based roadmap for Iraq','Test candidate bands on surveyed 5G sites, measure persistent gaps and compare additional sites with upgrades before wider deployment [1].')])
refs=[
('ITU-R, “Framework and overall objectives of the future development of IMT for 2030 and beyond,” Rec. M.2160-0, Nov. 2023.','https://www.itu.int/rec/R-REC-M.2160/en'),
('3GPP, “Study on channel model for frequencies from 0.5 to 100 GHz,” TR 38.901, sec. 7.4.1, Oct. 2025.','https://www.etsi.org/deliver/etsi_TR/138900_138999/138901/19.01.00_60/tr_138901v190100p.pdf'),
('OpenStreetMap contributors, “OpenStreetMap,” Baghdad building footprints and tags, Open Database License 1.0, Nov. 2026.','https://www.openstreetmap.org/copyright'),
('Y. Che et al., “3D-GloBFP: The first global three-dimensional building footprint dataset,” Earth Syst. Sci. Data, vol. 16, pp. 5357–5374, 2024.','https://doi.org/10.5194/essd-16-5357-2024'),
('F. Aït Aoudia et al., “Sionna RT: Technical Report,” arXiv:2504.21719, 2025.','https://arxiv.org/abs/2504.21719'),
('ITU-R, “Attenuation by atmospheric gases and related effects,” Rec. P.676-13, Aug. 2022.','https://www.itu.int/rec/R-REC-P.676-13-202208-I')]
for i,(t,url) in enumerate(refs):
 write(p.slides[9],38,96+i*69,38,54,f'[{i+1}]',17,True,blue)
 write(p.slides[9],79,96+i*69,600,54,t,16.5)
(o/'References.md').write_text('# References\n\n'+'\n\n'.join(f'[{i+1}] {t} [Original source]({url})' for i,(t,url) in enumerate(refs))+'\n\n[1] provides IMT-2030 context. It does not designate these candidate carriers. [2] provides the propagation comparison. [3] and [4] supply geometry, not survey validation. Map data © OpenStreetMap contributors under ODbL. [5] describes the ray-tracing method. [6] describes gaseous attenuation.\n',encoding='utf8')
p.core_properties.author='';p.core_properties.last_modified_by='';p.core_properties.title=title.replace('\n',' — ')
p.save(o/'Presentation_Final.pptx')

