from pptx import Presentation
from pathlib import Path
import sys
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
import pypdfium2 as pdf
o=Path('Results')
p=Presentation(o/'Presentation_Final.pptx')
if len(sys.argv)>1:
 for idx in [0,1,5,6,7]:
  for a in p.slides[0].shapes[idx].text_frame.paragraphs:
   for r in a.runs:r.text=' '.join(reversed(r.text.split()))
 p.save('printonly.pptx')
 quit()
c=Canvas(str(o/'Presentation_Final.pdf'),pagesize=(720,540))
c.setTitle(p.core_properties.title)
for i in range(10):
 im=Image.open(f'r{i}.png').convert('RGB')
 if i==5:im.crop((65,250,2045,1520)).save(o/'Figures/Methodology.png')
 c.drawImage(ImageReader(im),0,0,720,540);c.showPage()
c.save()
doc=pdf.PdfDocument(o/'Presentation_Final.pdf')
assert len(doc)==10
m=Image.new('RGB',(960,5*366),'#aaaaaa')
for i in range(10):m.paste(doc[i].render(scale=.66).to_pil(),(480*(i%2),366*(i//2)))
m.save('proof.jpg',quality=92)
