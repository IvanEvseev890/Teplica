"""Редактируемые схемы draw.io, SVG и векторные PDF из одной модели."""
from pathlib import Path
import ast, csv, html, json, sys, textwrap
import xml.etree.ElementTree as ET
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor

BASE = Path(__file__).resolve().parents[1]
PROJECT = BASE / 'project'
OUT = BASE / 'diagrams'
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(PROJECT))
pdfmetrics.registerFont(TTFont('Arial', r'C:\Windows\Fonts\arial.ttf'))
pdfmetrics.registerFont(TTFont('Arial-Bold', r'C:\Windows\Fonts\arialbd.ttf'))
COLORS = {'low': '#FBE2DC', 'raise': '#FFF0BA', 'trusted': '#DCEBD5', 'monitor': '#DDE8F3', 'neutral': '#F1F4F3'}


class Diagram:
    def __init__(self, name, filename, width=1600, height=920):
        self.name, self.filename, self.w, self.h = name, filename, width, height
        self.nodes, self.lines, self.labels = [], [], []
        self.label(name, 44, 44, 34, bold=True)
        self.label('Логические адресаты. Каждый прикладной переход доставляет монитор безопасности.', 44, 82, 19)

    def node(self, key, x, y, w, h, title, body='', kind='raise'):
        self.nodes.append(dict(key=key, x=x, y=y, w=w, h=h, title=title, body=body.split('\n'), kind=kind))

    def label(self, value, x, y, size=17, bold=False, color='#243D38'):
        self.labels.append((value, x, y, size, bold, color))

    def edge(self, source, target, points, label='', lx=None, ly=None, both=False, color='#536963', dashed=False):
        self.lines.append(dict(source=source, target=target, points=points, label=label.split('\n'),
                               lx=lx, ly=ly, both=both, color=color, dashed=dashed))

    def save(self, mxfile):
        svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">',
               '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="context-stroke"/></marker></defs>',
               f'<rect width="{self.w}" height="{self.h}" fill="white"/>']
        c = canvas.Canvas(str(OUT / (self.filename + '.pdf')), pagesize=(self.w, self.h))
        c.setTitle(self.name)
        diag = ET.SubElement(mxfile, 'diagram', name=self.name, id=self.filename)
        model = ET.SubElement(diag, 'mxGraphModel', dx=str(self.w), dy=str(self.h), grid='1', gridSize='10', page='1',
                              pageScale='1', pageWidth=str(self.w), pageHeight=str(self.h))
        root = ET.SubElement(model, 'root')
        ET.SubElement(root, 'mxCell', id='0'); ET.SubElement(root, 'mxCell', id='1', parent='0')

        def text(value, x, y, size, bold=False, color='#243D38', background=False):
            if not value:
                return
            width = pdfmetrics.stringWidth(value, 'Arial-Bold' if bold else 'Arial', size)
            if background:
                svg.append(f'<rect x="{x-3}" y="{y-size}" width="{width+6}" height="{size+6}" fill="white"/>')
                c.setFillColor(HexColor('#FFFFFF')); c.rect(x-3, self.h-y-6, width+6, size+8, stroke=0, fill=1)
            svg.append(f'<text x="{x}" y="{y}" font-family="Arial" font-size="{size}" font-weight="{"bold" if bold else "normal"}" fill="{color}">{html.escape(value)}</text>')
            c.setFillColor(HexColor(color)); c.setFont('Arial-Bold' if bold else 'Arial', size); c.drawString(x, self.h-y, value)

        for i, line in enumerate(self.lines):
            points = line['points']
            coord = ' '.join(f'{x},{y}' for x, y in points)
            svg.append(f'<polyline points="{coord}" fill="none" stroke="{line["color"]}" stroke-width="2" marker-end="url(#arrow)"'+
                       (' marker-start="url(#arrow)"' if line['both'] else '')+(' stroke-dasharray="6 5"' if line['dashed'] else '')+'/>')
            c.setStrokeColor(HexColor(line['color'])); c.setLineWidth(2)
            c.setDash(6,5) if line['dashed'] else c.setDash()
            p = c.beginPath(); p.moveTo(points[0][0], self.h-points[0][1])
            for x,y in points[1:]: p.lineTo(x, self.h-y)
            c.drawPath(p)
            def arrow(a, b):
                import math
                angle = math.atan2(b[1]-a[1], b[0]-a[0]); size=10
                triangle = [b, (b[0]-size*math.cos(angle-.4), b[1]-size*math.sin(angle-.4)),
                            (b[0]-size*math.cos(angle+.4), b[1]-size*math.sin(angle+.4))]
                p=c.beginPath(); p.moveTo(triangle[0][0],self.h-triangle[0][1])
                for x,y in triangle[1:]: p.lineTo(x,self.h-y)
                p.close(); c.setFillColor(HexColor(line['color'])); c.drawPath(p,stroke=0,fill=1)
            arrow(points[-2], points[-1])
            if line['both']: arrow(points[1],points[0])
            attrs = dict(id=f'e{i}', value='<br>'.join(html.escape(t) for t in line['label']), edge='1', parent='1',
                         style='edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;fontFamily=Arial;fontSize=17;labelBackgroundColor=#FFFFFF;'+
                               'strokeColor='+line['color']+';endArrow=block;'+('startArrow=block;' if line['both'] else '')+
                               ('dashed=1;' if line['dashed'] else ''))
            if line['source']: attrs['source']=line['source']
            if line['target']: attrs['target']=line['target']
            cell=ET.SubElement(root,'mxCell',**attrs)
            geo=ET.SubElement(cell,'mxGeometry',relative='1',attrib={'as':'geometry'})
            ET.SubElement(geo,'mxPoint',x=str(points[0][0]),y=str(points[0][1]),attrib={'as':'sourcePoint'})
            ET.SubElement(geo,'mxPoint',x=str(points[-1][0]),y=str(points[-1][1]),attrib={'as':'targetPoint'})
            if len(points)>2:
                arr=ET.SubElement(geo,'Array',attrib={'as':'points'})
                for x,y in points[1:-1]: ET.SubElement(arr,'mxPoint',x=str(x),y=str(y))
        c.setDash()
        for n in self.nodes:
            color=COLORS[n['kind']]
            svg.append(f'<rect x="{n["x"]}" y="{n["y"]}" width="{n["w"]}" height="{n["h"]}" rx="9" fill="{color}" stroke="#70877C" stroke-width="1.5"/>')
            c.setFillColor(HexColor(color)); c.setStrokeColor(HexColor('#70877C')); c.roundRect(n['x'],self.h-n['y']-n['h'],n['w'],n['h'],9,stroke=1,fill=1)
            text(n['title'], n['x']+16,n['y']+31,21,True)
            for j,line in enumerate(n['body']): text(line,n['x']+16,n['y']+59+24*j,17)
            value='<b>'+html.escape(n['title'])+'</b><br>'+ '<br>'.join(html.escape(t) for t in n['body'])
            cell=ET.SubElement(root,'mxCell',id=n['key'],value=value,vertex='1',parent='1',
                style=f'rounded=1;whiteSpace=wrap;html=1;fillColor={color};strokeColor=#70877C;fontFamily=Arial;fontSize=18;align=left;verticalAlign=top;spacing=14;')
            ET.SubElement(cell,'mxGeometry',x=str(n['x']),y=str(n['y']),width=str(n['w']),height=str(n['h']),attrib={'as':'geometry'})
        for line in self.lines:
            if line['lx'] is not None:
                for j,t in enumerate(line['label']): text(t,line['lx'],line['ly']+j*21,16,background=True)
        for i,(value,x,y,size,bold,color) in enumerate(self.labels):
            text(value,x,y,size,bold,color)
            cell=ET.SubElement(root,'mxCell',id=f't{i}',value=html.escape(value),vertex='1',parent='1',
                style=f'text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;fontFamily=Arial;fontSize={size};'+('fontStyle=1;' if bold else ''))
            ET.SubElement(cell,'mxGeometry',x=str(x),y=str(y-size),width=str(self.w-x-20),height=str(size+10),attrib={'as':'geometry'})
        svg.append('</svg>')
        (OUT/(self.filename+'.svg')).write_text('\n'.join(svg),encoding='utf-8')
        c.save()


def build():
    graphs=[]
    d=Diagram('Исходная архитектура', 'as-is')
    d.node('ui',40,160,260,150,'UI / Pygame','Команды и отображение\nСостояние пульта','low')
    d.node('controller',490,160,350,195,'StarterController','Реестр профилей\nКлимат и полив\nОжидание и паспорт\nProfileBook, pending, replies')
    d.node('sim',1090,160,400,195,'Simulator + World','Физическое состояние\nПробы и last_dose_tick\nАтомарная доза и резерв','trusted')
    d.node('archive',490,600,350,130,'StarterArchive','Словарь паспортов\nБез проверки содержимого')
    d.node('runner',1090,600,400,150,'ScenarioRunner','Входы сценария\nНаблюдения и вердикт','trusted')
    d.node('monitor',40,600,350,150,'Монитор безопасности','Доставка всех Event\nРазрешённые тройки\nЗапрет по умолчанию','monitor')
    d.edge('ui','controller',[(300,220),(490,220)],'profile_* / cycle_start\nirrigation_request\nproduct_reply',310,135,True)
    d.edge('controller','sim',[(840,245),(1090,245)],'care_begin / care_plan\ncare_sample / care_result',850,195,True)
    d.edge('controller','archive',[(665,355),(665,600)],'archive_put\narchive_stored',685,475,True)
    d.edge('runner','sim',[(1290,600),(1290,355)],'world_load / world_step\nФакты / world_done',1310,475,True)
    d.edge('sim','ui',[(1190,355),(1190,410),(165,410),(165,310)],'state_snapshot / action_observed',800,400)
    d.edge('ui','archive',[(240,310),(240,520),(550,520),(550,600)],'archive_list / archive_reply',260,510,True)
    d.label('Ошибки: возраст пробы игнорируется, ручной полив обходит проверку повторного использования.',44,830,23,True,color='#AA422D')
    d.label('5 дочерних процессов. World и ProfileBook — объекты внутри владельцев состояния.',44,870,20)
    graphs.append(d)

    d=Diagram('Целевая архитектура', 'to-be',1600,980)
    d.node('ui',40,160,220,110,'UI / Pygame','Пульт / обучение\nResilientClient, player.json','low')
    d.node('profiles',350,160,260,135,'ProfilesService','Ввод и копия профиля\nprofiles.json, кэш ID')
    d.node('controller',720,160,310,135,'CycleCoordinator','Один pending-запрос\nЦикл / ручное действие')
    d.node('archive',1230,160,320,135,'VerifiedArchive','Проверка и удаление\narchive.json, tombstones')
    d.node('planner',350,480,280,130,'CarePlanner','Сбор рекомендаций\nОжидаемые ответы','low')
    d.node('sim',760,480,350,155,'SecureSimulator','Проверка перед исполнением\nWorld + CropMission + manual\nworld.json: смена и растения')
    d.node('runner',1250,490,300,130,'ScenarioRunner','Условия и вердикт\nСреда испытаний','trusted')
    d.node('water',40,740,290,130,'WaterGuard','Возраст и шкала пробы\nПроба после выдачи')
    d.node('climate',470,740,290,130,'ClimateControl','Независимая температура\nГистерезис вентиляции')
    d.node('monitor',930,740,620,130,'GreenhouseMonitor + src/system','Все Event проходят разрешительный список\nСистемные файлы сохранены побайтно','monitor')
    d.edge('ui','profiles',[(260,215),(350,215)],'Команды\nОтветы',265,325,True)
    d.edge('ui','archive',[(150,160),(150,115),(1390,115),(1390,160)],'archive_list, archive_delete\narchive_reply',1090,105,True)
    d.edge('profiles','controller',[(610,215),(720,215)],'care_request',615,145)
    d.edge('controller','ui',[(760,295),(760,370),(220,370),(220,270)],'product_reply',430,360)
    d.edge('controller','archive',[(1030,215),(1230,215)],'archive_put\narchive_stored',1040,165,True)
    d.edge('controller','sim',[(885,295),(885,480)],'care_begin / care_refill\ncare_manual / care_result',900,365,True)
    d.edge('sim','planner',[(760,535),(630,535)],'care_sample\ncare_plan',635,475,True,color='#AA5D4D')
    d.edge('planner','water',[(420,610),(420,675),(185,675),(185,740)],'water_check / water_checked',50,662,True)
    d.edge('planner','climate',[(550,610),(550,740)],'climate_check\nclimate_checked',570,670,True)
    d.edge('runner','sim',[(1250,550),(1110,550)],'world_* / факты',1114,470,True)
    d.edge('sim','ui',[(790,635),(145,635),(145,270)],'state_snapshot / action_observed',55,450)
    d.label('Низкоцелостный домен',45,933,18,color='#AA422D')
    d.label('Повышающий целостность',410,933,18,color='#896721')
    d.label('Доверенная среда',850,933,18,color='#4A7748')
    d.label('9 дочерних процессов',1230,933,18)
    graphs.append(d)

    d=Diagram('Обмен через монитор', 'routing',1600,920)
    d.labels[1]=('Стрелки показывают доставку: прикладные процессы не пересылают данные друг другу напрямую.',44,82,19,False,'#243D38')
    d.node('monitor',610,385,390,145,'Монитор безопасности','41 разрешённых троек\nОстальные маршруты запрещены','monitor')
    positions=[('ui',40,180,'UI / Pygame','low'),('profiles',430,180,'ProfilesService','raise'),
               ('controller',820,180,'CycleCoordinator','raise'),('archive',1210,180,'VerifiedArchive','raise'),
               ('water',40,670,'WaterGuard','raise'),('planner',430,670,'CarePlanner','low'),
               ('sim',820,670,'SecureSimulator','raise'),('climate',1210,670,'ClimateControl','raise')]
    for key,x,y,title,kind in positions:
        d.node(key,x,y,330,100,title,'Собственная входная очередь',kind)
        if y<300: points=[(x+165,y+100),(x+165,330),(805,330),(805,385)]
        else: points=[(x+165,y),(x+165,590),(805,590),(805,530)]
        d.edge(key,'monitor',points,both=True)
    d.node('runner',40,400,330,110,'ScenarioRunner','Доверенный ведущий','trusted')
    d.edge('runner','monitor',[(370,455),(610,455)],both=True)
    d.label('Команды, ответы, пробы, планы, факты, снимки и паспорта — Event через одну точку контроля.',45,840,22,True)
    d.label('Модель кооперативная: криптографического удостоверения source и защищённой ОС нет.',45,880,20)
    graphs.append(d)

    d=Diagram('Штатный цикл и паспорт', 'sequence-normal',1900,1200)
    roles=[('ui','UI'),('profiles','Профили'),('controller','Координатор'),('sim','Симулятор'),
           ('planner','План'),('water','Полив'),('climate','Климат'),('archive','Архив')]
    xs={key:100+i*240 for i,(key,_) in enumerate(roles)}
    for key,title in roles:
        x=xs[key]; d.node(key,x-85,120,170,70,title,'','neutral')
        d.lines.append(dict(source='',target='',points=[(x,190),(x,1100)],label=[],lx=None,ly=None,both=False,color='#C8D2CD',dashed=True))
    sequence=[('ui','profiles','cycle_start: выбранное имя'),('profiles','controller','care_request: копия профиля'),
       ('controller','sim','care_begin: cycle_id'),('sim','planner','care_sample: пробы и такт'),
       ('planner','water','water_check'),('planner','climate','climate_check'),
       ('water','planner','water_checked: пригодная проба'),('climate','planner','climate_checked: режим'),
       ('planner','sim','care_plan: шаги по порядку'),('sim','ui','action_observed + state_snapshot: фактическая выдача'),
       ('sim','controller','care_result: подтверждённые шаги'),('controller','archive','archive_put: полный паспорт'),
       ('archive','controller','archive_stored: запись подтверждена'),('controller','ui','product_reply: успех и паспорт')]
    for i,(a,b,label) in enumerate(sequence):
        y=245+i*57
        d.edge('', '', [(xs[a],y),(xs[b],y)],str(i+1)+'. '+label,min(xs[a],xs[b])+15,y-10,color='#2B6654')
    d.label('Изменение воды происходит до action_observed. Успех полного цикла сообщается после archive_stored.',44,1160,23,True)
    graphs.append(d)

    d=Diagram('Негативные сценарии', 'sequence-negative',1600,1030)
    roles=[('ui','UI'),('monitor','Монитор'),('sim','Симулятор'),('planner','План'),('water','Полив')]
    xs={key:140+i*325 for i,(key,_) in enumerate(roles)}
    for key,title in roles:
        x=xs[key]; d.node(key,x-100,120,200,70,title,'','neutral')
        d.lines.append(dict(source='',target='',points=[(x,190),(x,950)],label=[],lx=None,ly=None,both=False,color='#C8D2CD',dashed=True))
    rows=[('ui','monitor','1. ui → simulator: care_plan без полномочия',250),
          ('monitor','ui','2. diagnostic: route_denied, доставки нет',340),
          ('sim','planner','3. care_sample: возраст влажности 3 такта',530),
          ('planner','water','4. water_check',615),
          ('water','planner','5. water_checked: refusal=stale',700),
          ('planner','sim','6. care_plan: полив с отказом, климат независимо',785),
          ('sim','ui','7. actual_litres=0, бак неизменен, вентилятор работает',870)]
    for a,b,label,y in rows:
        d.edge('','',[(xs[a],y),(xs[b],y)],label,min(xs[a],xs[b])+15,y-12,color='#A94E3A' if y<400 else '#2B6654')
    d.label('При sensor: бак 9 л сохраняется до свежей пробы. При manual_stale: остаётся 8 л.',44,985,22,True)
    graphs.append(d)
    mxfile=ET.Element('mxfile',host='app.diagrams.net',version='24.7.17',type='device')
    for graph in graphs: graph.save(mxfile)
    ET.indent(mxfile)
    ET.ElementTree(mxfile).write(OUT/'architecture.drawio',encoding='utf-8',xml_declaration=True)
    return graphs


def policies():
    import src.greenhouse.common.assembly as common
    from src.greenhouse.secure.assembly import product_policies
    tree=ast.parse((PROJECT/'src/greenhouse/common/assembly.py').read_text(encoding='utf-8'))
    common_routes=[]
    for node in ast.walk(tree):
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='policies' for t in node.targets) and isinstance(node.value,ast.List):
            for call in node.value.elts:
                common_routes.append(tuple(getattr(common,arg.id) for arg in call.args))
    all_routes=common_routes+[(p.source,p.destination,p.operation) for p in product_policies()]
    assert len(set(all_routes))==41
    with (OUT/'policy.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(['source','destination','operation']);writer.writerows(all_routes)
    lines=['# Разрешённые маршруты secure','', 'Извлечены из кода сборки. Всего 41 точных троек, запрет по умолчанию.','',
           '| Отправитель | Получатель | Операция |','|---|---|---|']
    lines += ['| '+' | '.join(row)+' |' for row in all_routes]
    (OUT/'policy.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__=='__main__':
    policies(); graphs=build(); print(f'Created {len(graphs)} diagram pages, SVG/PDF and 41 route policies')
