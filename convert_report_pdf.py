from pathlib import Path
import textwrap
src = Path('Rapport_avancement_branches_agents.md').read_text(encoding='utf-8')
lines = []
for raw in src.splitlines():
    s = raw.strip()
    if not s:
        lines.append('')
    elif s.startswith('|'):
        cells = [c.strip() for c in s.strip('|').split('|')]
        if all(set(c) <= set('-: ') for c in cells):
            continue
        lines.append('  |  '.join(cells))
    elif s.startswith('#'):
        lines.extend(['', s.lstrip('#').strip().upper(), ''])
    elif s.startswith('>'):
        lines.append(s[1:].strip())
    elif s.startswith('- '):
        lines.append('• ' + s[2:])
    else:
        lines.append(s.replace('`','').replace('**',''))
wrapped=[]
for line in lines:
    wrapped.extend(textwrap.wrap(line, width=93, subsequent_indent='    ', break_long_words=True) if line else [''])
# Basic PDF with Helvetica, WinAnsi text, A4 pages
pages=[wrapped[i:i+48] for i in range(0,len(wrapped),48)]
objs=[]
def obj(data): objs.append(data); return len(objs)
font=obj(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
page_ids=[]
for page in pages:
    stream='BT\n/F1 9 Tf\n48 795 Td\n12 TL\n' + ''.join('(' + t.replace('\\','\\\\').replace('(','\\(').replace(')','\\)') + ') Tj T*\n' for t in page) + 'ET'
    st=stream.encode('cp1252','replace')
    content=obj(b'<< /Length '+str(len(st)).encode()+b' >>\nstream\n'+st+b'\nendstream')
    pid=obj(b'')
    page_ids.append((pid,content))
pages_id=obj(b'')
for pid,content in page_ids:
    objs[pid-1]=f'<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 {font} 0 R >> >> /Contents {content} 0 R >>'.encode()
objs[pages_id-1]=('<< /Type /Pages /Kids ['+' '.join(f'{pid} 0 R' for pid,_ in page_ids)+f'] /Count {len(page_ids)} >>').encode()
root=obj(f'<< /Type /Catalog /Pages {pages_id} 0 R >>'.encode())
out=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n'); offsets=[0]
for i,o in enumerate(objs,1):
    offsets.append(len(out)); out.extend(f'{i} 0 obj\n'.encode()+o+b'\nendobj\n')
xref=len(out); out.extend(f'xref\n0 {len(objs)+1}\n0000000000 65535 f \n'.encode())
for off in offsets[1:]: out.extend(f'{off:010} 00000 n \n'.encode())
out.extend(f'trailer\n<< /Size {len(objs)+1} /Root {root} 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
Path('Rapport_avancement_branches_agents.pdf').write_bytes(out)
print(f'PDF créé: {len(pages)} pages, {len(out)} octets')
