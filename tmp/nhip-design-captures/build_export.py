from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
import json, csv, html, math, shutil, zipfile

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'tmp' / 'nhip-design-captures'
OUT = ROOT / 'output' / 'nhip-design-images'
PROJECT = ROOT / 'sites' / 'nhip-ticket-design'
records = json.loads((RAW / 'manifest.json').read_text(encoding='utf-8'))
# Use the unobscured MoMo state for the isolated mobile payment controls.
# Both payment screens have identical measured geometry; the later state has no limit toast.
mobile_vnpay = next(r for r in records if r['mode']=='mobile' and r['name']=='11-checkout-vnpay')
mobile_momo = next(r for r in records if r['mode']=='mobile' and r['name']=='12-checkout-momo')
mobile_momo['regions']['payment-methods'] = mobile_vnpay['regions'].pop('payment-methods')
old_payment_crop = OUT / 'sections' / 'mobile-11-checkout-vnpay-payment-methods.png'
if old_payment_crop.exists():
    old_payment_crop.unlink()
assert len(records) == 66
assert len({(r['mode'], r['name']) for r in records}) == 66
for mode in ('desktop', 'mobile', 'sections', 'documents'):
    (OUT / mode).mkdir(parents=True, exist_ok=True)

items, crop_warnings = [], []
section_titles = {
    'header':'Header and account navigation', 'introduction':'Home introduction',
    'featured-event':'Featured concert', 'queue-information':'Waiting room introduction',
    'event-discovery':'Event discovery and filters', 'brand-story':'Brand story', 'footer':'Footer and help links',
    'event-detail-dialog':'Event details dialog', 'sale-schedule-dialog':'Sale schedule dialog',
    'seat-map':'Venue map and seat availability', 'booking-summary-empty':'Empty booking summary',
    'seat-selection':'Selected seats on the venue map', 'booking-summary-selected':'Selected ticket summary',
    'customer-information':'Customer contact form', 'payment-methods':'Payment method selection',
    'checkout-summary':'Checkout price summary', 'purchase-confirmation':'Purchase confirmation',
    'sample-ticket':'Electronic ticket preview', 'account-navigation':'Account navigation',
    'next-event-ticket':'Next event ticket', 'account-order-history':'Recent orders',
    'order-progress':'Order progress timeline', 'recipient-and-payment':'Recipient and payment details',
    'individual-ticket':'Individual ticket and download', 'order-documents':'Order documents',
    'document-download-options':'Document download controls', 'invoice-request-empty':'Invoice request entry',
    'invoice-request-dialog':'Invoice request dialog', 'invoice-request-saved':'Saved invoice details',
    'user-profile-form':'Profile contact form', 'empty-event-results':'No matching events',
}

def add(category, name, title, rel, **extra):
    with Image.open(OUT / rel) as im:
        im.verify()
    with Image.open(OUT / rel) as im:
        width, height = im.size
    items.append(dict(category=category, name=name, title=title, file=rel,
                      width=width, height=height, **extra))

for r in sorted(records, key=lambda r:(r['mode'],r['name'])):
    source = RAW / r['mode'] / (r['name'] + '.jpg')
    im = Image.open(source).convert('RGB')
    if r['mode'] == 'mobile':
        assert r['viewport']['width'] == 390, r['name']
        assert im.width < 450, (r['name'], im.size)
        assert r.get('heading'), r['name']
    im.save(OUT / r['file'], optimize=True)
    add(r['mode'],r['name'],r['title'],r['file'],capture='full-page' if r['fullPage'] else 'viewport',
        viewport=r['viewport'],heading=r.get('heading'),dialog=r.get('dialog'))
    if r['fullPage']:
        # Full-page captures preserve CSS pixel scale; scrollbar removal is not a resize.
        sx = sy = im.height / r['pageHeight']
    else:
        sx, sy = im.width / r['viewport']['width'], im.height / r['viewport']['height']
    for key, rect in r.get('regions',{}).items():
        x1, y1 = math.floor((rect['x']-8)*sx), math.floor((rect['y']-8)*sy)
        x2, y2 = math.ceil((rect['x']+rect['width']+8)*sx), math.ceil((rect['y']+rect['height']+8)*sy)
        box = (max(0,x1),max(0,y1),min(im.width,x2),min(im.height,y2))
        assert box[2] > box[0] and box[3] > box[1], (r['name'],key,box)
        if x2 > im.width+20 or y2 > im.height+20:
            crop_warnings.append(dict(screen=r['mode']+'/'+r['name'],region=key,box=[x1,y1,x2,y2],image=list(im.size)))
        rel = f"sections/{r['mode']}-{r['name']}-{key}.png"
        im.crop(box).save(OUT / rel,optimize=True)
        add('sections',r['mode']+'-'+r['name']+'-'+key,
            section_titles.get(key,key.replace('-',' ').title())+' · '+r['mode'].title(),rel,
            source=r['file'],region=rect)

docs = [
    ('single-ticket-1.png','01-electronic-ticket.png','Individual electronic ticket'),
    ('ticket-1.png','02-ticket-bundle-page-1.png','Ticket bundle · page 1'),
    ('ticket-2.png','03-ticket-bundle-page-2.png','Ticket bundle · page 2'),
    ('booking-1.png','04-booking-confirmation.png','Booking confirmation'),
    ('seating-1.png','05-seating-confirmation.png','Seat assignment confirmation'),
    ('payment-1.png','06-payment-confirmation.png','Payment confirmation'),
    ('invoice-1.png','07-invoice-request-summary.png','Invoice request summary'),
]
for src,dest,title in docs:
    shutil.copyfile(PROJECT/'qa'/'pdfs'/src,OUT/'documents'/dest)
    add('documents',Path(dest).stem,title,'documents/'+dest,capture='PDF preview')

font_path = PROJECT/'dist'/'assets'/'BeVietnamPro-Regular.ttf'
bold_path = PROJECT/'dist'/'assets'/'BeVietnamPro-SemiBold.ttf'
def font(size,bold=False):
    return ImageFont.truetype(str(bold_path if bold else font_path),size)

def sheet(entries, dest, cols=4, tile_w=360, image_h=440, title='NHỊP / DESIGN EXPORT'):
    rows = math.ceil(len(entries)/cols)
    pad,gap,top,label_h = 30,20,104,70
    canvas = Image.new('RGB',(pad*2+cols*tile_w+(cols-1)*gap,top+rows*(image_h+label_h+gap)+pad),'#eeeae3')
    draw = ImageDraw.Draw(canvas)
    draw.text((pad,24),title,font=font(27,True),fill='#17392e')
    draw.text((pad,63),'Actual interface captures · desktop / mobile · sample data',font=font(15),fill='#625e55')
    for i,item in enumerate(entries):
        x=pad+(i%cols)*(tile_w+gap); y=top+(i//cols)*(image_h+label_h+gap)
        draw.rectangle((x,y,x+tile_w,y+image_h),fill='#faf8f3',outline='#c8c3b8',width=1)
        im=Image.open(OUT/item['file']).convert('RGB')
        # Show the beginning at a readable scale; the full files remain uncropped.
        scale=min(tile_w/im.width,image_h/im.height) if item['category']=='mobile' and item.get('capture')=='viewport' else tile_w/im.width
        resized=im.resize((max(1,round(im.width*scale)),max(1,round(im.height*scale))),Image.Resampling.LANCZOS)
        visible=resized.crop((0,0,tile_w,min(image_h,resized.height)))
        if resized.width < tile_w:
            visible=resized
        canvas.paste(visible,(x+(tile_w-visible.width)//2,y))
        text=item['title']
        words=text.split(); lines=[]; current=''
        for word in words:
            test=(current+' '+word).strip()
            if draw.textlength(test,font=font(15,True))>tile_w-12 and current:
                lines.append(current); current=word
            else: current=test
        if current:lines.append(current)
        for j,line in enumerate(lines[:2]):draw.text((x+3,y+image_h+8+j*21),line,font=font(15,True),fill='#242924')
        draw.text((x+3,y+image_h+50),f"{item['category'].upper()} · {item['width']} × {item['height']}",font=font(11),fill='#6d6a63')
    canvas.save(dest,quality=90) if str(dest).endswith('.jpg') else canvas.save(dest,optimize=True)

for mode in ('desktop','mobile'):
    group=[i for i in items if i['category']==mode]
    for offset in range(0,len(group),8):
        sheet(group[offset:offset+8],RAW/f'review-{mode}-{offset//8+1}.jpg',cols=4,tile_w=300,image_h=420,title=f'NHỊP / {mode.upper()} / {offset+1}–{min(offset+8,len(group))}')

overview_names = [('desktop','01-home'),('desktop','06-waiting-room'),('desktop','09-seat-selection-selected'),
                  ('desktop','11-checkout-vnpay'),('desktop','14-purchase-success'),('desktop','15-account-overview'),
                  ('desktop','16-my-tickets'),('desktop','20-order-detail'),('desktop','21-documents-center'),
                  ('desktop','22-invoice-request-form'),('mobile','09b-sticky-booking-bar'),('mobile','24-user-profile')]
overview=[next(i for i in items if i['category']==m and i['name']==n) for m,n in overview_names]
sheet(overview,OUT/'overview.png',cols=4,tile_w=360,image_h=420)

counts={c:sum(i['category']==c for i in items) for c in ['desktop','mobile','sections','documents']}
manifest={'project':'Nhịp concert booking · design export','exportDate':'2026-12-06',
          'description':'Screenshots and section crops of the implemented interactive design, plus sample PDF page previews.',
          'totalImages':len(items),'counts':counts,'images':items}
(OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
with (OUT/'manifest.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=['category','title','file','width','height']);w.writeheader()
    w.writerows({k:i[k] for k in w.fieldnames} for i in items)

def card(item):
    path=html.escape(item['file'],quote=True);title=html.escape(item['title']);category=item['category']
    return f'''<article class="card" data-category="{category}"><a class="preview {category}" href="{path}" target="_blank"><img src="{path}" alt="{title}" loading="lazy"></a><div class="details"><span class="kind">{category} · {item['width']} × {item['height']}</span><h2>{title}</h2><p class="filename">{path}</p><a class="download" href="{path}" download>Download PNG <span>↗</span></a></div></article>'''

gallery='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Nhịp — Design image gallery</title><style>
:root{color-scheme:light;--ink:#1c2d25;--green:#244d3e;--paper:#f7f5ee;--line:#d7d5c8}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",sans-serif}header{padding:42px max(24px,5vw) 30px;border-bottom:1px solid var(--line)}.eyebrow{text-transform:uppercase;font-size:12px;letter-spacing:.17em;color:var(--green)}h1{font-family:Georgia,serif;font-size:clamp(36px,5vw,64px);letter-spacing:-.04em;font-weight:500;margin:12px 0}header p{max-width:780px;line-height:1.7;color:#62675c}.meta{font-size:13px}.toolbar{display:flex;gap:8px;flex-wrap:wrap;padding:20px max(24px,5vw);background:var(--paper);position:sticky;top:0;z-index:1;border-bottom:1px solid var(--line)}button{border:1px solid #bfc5b8;background:transparent;border-radius:3px;color:var(--ink);padding:10px 15px;cursor:pointer;font:inherit;font-size:13px}button[aria-pressed=true]{background:var(--green);border-color:var(--green);color:white}.grid{padding:28px max(24px,5vw) 60px;display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:22px}.card{border:1px solid var(--line);background:#fffdf8;min-width:0}.card[hidden]{display:none}.preview{display:block;height:295px;overflow:hidden;background:#ebe9e1;border-bottom:1px solid var(--line);padding:12px}.preview img{width:100%;height:auto;display:block;object-fit:contain;object-position:top}.preview.mobile img{max-width:180px;margin:auto}.preview.documents img{max-height:270px;object-fit:contain}.details{padding:18px}.kind{text-transform:uppercase;font-size:10px;letter-spacing:.08em;color:#6b7165}h2{font-size:16px;line-height:1.4;margin:10px 0;min-height:45px}.filename{font-size:11px;color:#73776e;overflow-wrap:anywhere;min-height:32px}.download{display:flex;justify-content:space-between;border-top:1px solid var(--line);padding-top:12px;color:var(--green);text-decoration:none;font-size:13px;font-weight:600}.total{margin-left:auto;align-self:center;font-size:12px;color:#73776e}footer{padding:24px max(24px,5vw);border-top:1px solid var(--line);color:#73776e;font-size:12px}a:focus-visible,button:focus-visible{outline:3px solid #d78550;outline-offset:3px}@media(max-width:600px){header{padding-top:28px}.total{width:100%;margin:4px 0}.grid{grid-template-columns:1fr}.preview{height:350px}}
</style><header><div class="eyebrow">Nhịp / Interface archive</div><h1>Every screen. Every detail.</h1><p>Desktop and mobile screens, individual website sections, and document previews from the concert booking design. Open any image at full size or download its PNG file.</p><div class="meta">__COUNTS__ · Exported 06 December 2026</div></header><nav class="toolbar" aria-label="Image categories"><button data-filter="all" aria-pressed="true">All images</button><button data-filter="desktop" aria-pressed="false">Desktop</button><button data-filter="mobile" aria-pressed="false">Mobile</button><button data-filter="sections" aria-pressed="false">Sections</button><button data-filter="documents" aria-pressed="false">Documents</button><span class="total" id="total"></span></nav><main class="grid">__CARDS__</main><footer>Design prototype with sample event, ticket and payment data. Invoice request and payment confirmation previews are not issued tax invoices. Overview: <a href="overview.png">contact sheet</a> · <a href="manifest.csv">file list</a>.</footer><script>const cards=[...document.querySelectorAll('.card')];function show(category){cards.forEach(c=>c.hidden=category!=='all'&&c.dataset.category!==category);document.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.filter===category));document.querySelector('#total').textContent=cards.filter(c=>!c.hidden).length+' images';}document.querySelectorAll('[data-filter]').forEach(b=>b.addEventListener('click',()=>show(b.dataset.filter)));show('all');</script></html>'''
gallery=gallery.replace('__CARDS__',''.join(card(i) for i in items)).replace('__COUNTS__',' · '.join(f'{v} {k}' for k,v in counts.items()))
(OUT/'index.html').write_text(gallery,encoding='utf-8')
from html.parser import HTMLParser
class LinkCheck(HTMLParser):
    def handle_starttag(self,tag,attrs):
        for key,value in attrs:
            if key in ('href','src') and value:
                assert (OUT/value).is_file(), value
LinkCheck().feed(gallery)
(OUT/'README.txt').write_text(f'''NHỊP — DESIGN IMAGE EXPORT
Exported: 06 December 2026

Open index.html to browse the gallery. Every card links to a separate PNG.

{len(items)} design PNG images:
- Desktop: {counts['desktop']} full screens and interface states
- Mobile: {counts['mobile']} full screens and interface states (390 × 844 CSS viewport)
- Sections: {counts['sections']} individual interface crops
- Documents: {counts['documents']} rendered sample PDF page previews

overview.png is an additional contact sheet; manifest.csv and manifest.json list the design files and pixel dimensions.
Full-page PNGs preserve the complete page height. Viewport PNGs show dialogs, mobile sticky controls and scrolling form states. Section crops isolate individual website features.

Coverage: discovery, search, event filters/details/reminders, sale schedule, waiting room/admission, assigned seating/selection/limits, checkout/payment methods/validation, purchase confirmation, account overview, ticket wallet/upcoming/past filters, orders/order details, documents, invoice request form/saved details, profile/save feedback, help, terms, privacy, about, empty results and unknown orders.

These are raster exports of the existing implemented prototype, not editable vector files. They use sample data; they do not demonstrate production capacity, real authentication, payment processing or issued tax invoices.
''',encoding='utf-8')

zip_path=ROOT/'output'/'nhip-design-images.zip'
with zipfile.ZipFile(zip_path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for path in sorted(OUT.rglob('*')):
        if path.is_file():z.write(path,Path(OUT.name)/path.relative_to(OUT))
with zipfile.ZipFile(zip_path) as z:
    assert z.testzip() is None
for item in items:
    assert (OUT/item['file']).is_file()
assert len(list(OUT.rglob('*.png'))) == len(items)+1
print(json.dumps({'totalDesignImages':len(items),'counts':counts,'zipBytes':zip_path.stat().st_size,'cropWarnings':crop_warnings},ensure_ascii=False,indent=2))
