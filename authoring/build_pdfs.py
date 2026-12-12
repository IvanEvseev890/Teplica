"""PDF-презентация и отчёт с исходниками оформления, только локальные материалы."""
from pathlib import Path
import html, json, re
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether
from reportlab.lib.utils import ImageReader
from pypdf import PdfReader, PdfWriter

BASE=Path(__file__).resolve().parents[1]
PROJECT=BASE/'project'
SHOTS=PROJECT/'evidence/screenshots'
WORK=Path(__file__).resolve().parent
INFO=json.loads((BASE/'release_info.json').read_text(encoding='utf-8'))
pdfmetrics.registerFont(TTFont('Arial',r'C:\Windows\Fonts\arial.ttf'))
pdfmetrics.registerFont(TTFont('Arial-Bold',r'C:\Windows\Fonts\arialbd.ttf'))
pdfmetrics.registerFont(TTFont('Arial-Italic',r'C:\Windows\Fonts\ariali.ttf'))
INK='#173F35'; MUTED='#527067'; PAPER='#F5F8F3'; GREEN='#267356'; RED='#AF4F3B'; GOLD='#EDC96F'


def build_deck():
    c=canvas.Canvas(str(BASE/'presentation_3.2.pdf'),pagesize=(1280,720))
    c.setTitle('Автономная смена — защищённое управление теплицей')
    c.setAuthor('Учебное решение на основе выданного комплекта')
    notes=[]
    def rect(x,y,w,h,fill,stroke=None,r=0):
        c.setFillColor(HexColor(fill));c.setStrokeColor(HexColor(stroke or fill))
        if r: c.roundRect(x,y,w,h,r,fill=1,stroke=bool(stroke))
        else: c.rect(x,y,w,h,fill=1,stroke=bool(stroke))
    def text(s,x,y,size=22,bold=False,color=INK):
        c.setFillColor(HexColor(color));c.setFont('Arial-Bold' if bold else 'Arial',size);c.drawString(x,y,s)
        assert x+pdfmetrics.stringWidth(s,'Arial-Bold' if bold else 'Arial',size)<1270, (s,x,size)
    def para(s,x,top,width,size=23,color=INK,bold=False,leading=None):
        st=ParagraphStyle('slide',fontName='Arial-Bold' if bold else 'Arial',fontSize=size,leading=leading or size*1.35,textColor=HexColor(color))
        p=Paragraph(html.escape(s).replace('\n','<br/>'),st);w,h=p.wrap(width,1000);p.drawOn(c,x,top-h);return top-h
    def line(x1,y1,x2,y2,color=GREEN,width=2):
        c.setStrokeColor(HexColor(color));c.setLineWidth(width);c.line(x1,y1,x2,y2)
    def arrow(points,color=GREEN,both=False):
        import math
        for a,b in zip(points,points[1:]):line(*a,*b,color=color)
        def tip(a,b):
            angle=math.atan2(b[1]-a[1],b[0]-a[0]);p=c.beginPath();p.moveTo(*b)
            for delta in(-.45,.45):p.lineTo(b[0]-11*math.cos(angle+delta),b[1]-11*math.sin(angle+delta))
            p.close();c.setFillColor(HexColor(color));c.drawPath(p,fill=1,stroke=0)
        tip(points[-2],points[-1])
        if both:tip(points[1],points[0])
    def node(title,sub,x,y,w=220,h=90,kind='raise'):
        fill={'low':'#FBE2DC','raise':'#FFF0BA','monitor':'#DDE8F3','trusted':'#DCEBD5'}[kind]
        rect(x,y,w,h,fill,r=6);text(title,x+14,y+h-29,20,True)
        if sub:para(sub,x+14,y+h-43,w-28,17,leading=21)
    def fit_image(name,x,y,w,h):
        img=ImageReader(str(SHOTS/name));iw,ih=img.getSize();scale=min(w/iw,h/ih)
        dw,dh=iw*scale,ih*scale;c.drawImage(img,x+(w-dw)/2,y+(h-dh)/2,dw,dh)
    def start(title,num,subtitle=None):
        rect(0,0,1280,720,PAPER);text(title,48,653,36,True)
        if subtitle:para(subtitle,49,615,1180,21,color=MUTED)
        notes.append({'slide':num,'title':title})
    def footer(num,source):
        text(source,48,27,11,color=MUTED);text(str(num),1215,27,12,color=MUTED)
        c.showPage()
    # 1. Минимальный титул и крупный фрагмент фактической камеры.
    rect(0,0,1280,720,INK)
    img=ImageReader(str(SHOTS/'00_workspace.png'))
    # Обрезка выполняется только рамкой PDF, исходный снимок сохранён целиком.
    crop=(27,145,795,523); left=620; width=660; height=720
    source_w,source_h=1280,800; scale=max(width/(crop[2]-crop[0]),height/(crop[3]-crop[1]))
    clip=c.beginPath();clip.rect(left,0,width,height);c.saveState();c.clipPath(clip,stroke=0)
    sx=left+(width-(crop[2]-crop[0])*scale)/2-crop[0]*scale
    sy=(height-(crop[3]-crop[1])*scale)/2-(source_h-crop[3])*scale
    c.drawImage(img,sx,sy,source_w*scale,source_h*scale);c.restoreState()
    text('Автономная',50,502,57,True,color='#FFFFFF');text('смена',50,433,57,True,color='#FFFFFF')
    para('Защищённое управление\nучебной теплицей',53,365,520,29,color='#E4F0E7')
    text('Хакатон ПетрГУ, версия 3.2',53,155,21,color='#D0E0D5')
    c.setFont('Arial-Italic',19);c.setFillColor(HexColor('#D0E0D5'));c.drawString(53,114,'13 декабря 2026 года')
    text('Кадр работающего учебного стенда',650,25,11,color='#FFFFFF')
    notes.append({'slide':1,'title':'Автономная смена','sources':['README.md; фактический кадр 00_workspace.png']});c.showPage()
    # 2. Сравнение на одном наборе входов.
    start('Доработка проходит все шесть испытаний',2,'Ожидания и входные данные fixtures/shift.json сохранены')
    rows=[('Испытание','Прототип','secure'),('Штатный полив','PASS','PASS'),('Перегрев','PASS','PASS'),
          ('Резерв воды','PASS','PASS'),('Отказ датчика','FAIL','PASS'),('Ручная старая проба','FAIL','PASS'),('Вторая порция','FAIL','PASS')]
    for i,(label,a,b) in enumerate(rows):
        y=543-i*57
        if i==0:rect(48,y-15,785,49,INK)
        elif i%2==0:rect(48,y-15,785,49,'#EAF0E8')
        text(label,64,y,21,i==0,color='#FFFFFF' if i==0 else INK)
        text(a,490,y,22,True,color='#FFFFFF' if i==0 else GREEN if a=='PASS' else RED)
        text(b,680,y,22,True,color='#FFFFFF' if i==0 else GREEN)
    text('3 / 6',910,465,65,True,color=MUTED);text('ранний прототип',910,424,23,color=MUTED)
    text('6 / 6',910,287,65,True,color=GREEN);text('после доработки',910,245,23,color=MUTED)
    footer(2,'Источник: выданные испытания и сохранённые журналы двух сборок')
    # 3. Исходный компонент совмещает обязанности.
    start('Исходный контроллер совмещал обязанности',3)
    node('UI / Pygame','Команды и камера',48,335,220,105,'low')
    node('StarterController','Профили\nПлан полива и климата\nОжидание\nПаспорт',390,285,300,230)
    node('Simulator + World','Датчики и физические эффекты',860,385,335,110,'trusted')
    node('StarterArchive','Хранение паспортов',860,180,335,100)
    arrow([(268,389),(390,389)],both=True);text('Команды',280,411,17)
    arrow([(690,440),(860,440)],both=True);text('План / пробы',708,465,17)
    arrow([(690,330),(770,330),(770,230),(860,230)],both=True)
    rect(48,85,1147,70,'#DDE8F3');text('Монитор доставляет все Event по разрешённым маршрутам',70,110,24,True)
    para('Возраст пробы игнорировался. Ручной полив обходил проверку её повторного использования.',48,254,650,24,color=RED)
    footer(3,'Источник: StarterController, common/care.py и исходная архитектура комплекта')
    # 4. Пять целей.
    start('Пять целей задают проверяемые условия',4)
    goals=[('ЦБ1','Порция 2 л, резерв 1 л, повтор ID без второй выдачи'),
           ('ЦБ2','Пробе не больше 2 тактов, она снята после предыдущего полива'),
           ('ЦБ3','Отказ полива сохраняет независимый контроль климата'),
           ('ЦБ4','Маршрут без разрешения в политике не меняет систему'),
           ('ЦБ5','Один согласованный паспорт после полного подтверждённого цикла')]
    for i,(key,value) in enumerate(goals):
        y=542-i*78;text(key,48,y,27,True,color=GREEN);para(value,165,y+27,1030,25)
        if i<4:line(165,y-20,1200,y-20,color='#D6E0D5',width=1)
    para('Предположения: физическая защита и пригодная вода. Датчик влажности может отказать.',48,128,1150,21,color=MUTED)
    footer(4,'Источник: предметные правила и разработанные цели безопасности')
    # 5. Целевая декомпозиция.
    start('Окончательный допуск расположен у оборудования',5,'Раздельные процессы профилей, координации, плана, полива, климата и архива')
    node('UI','Пульт',48,450,180,80,'low');node('Профили','Проверка ввода',295,450,190,80)
    node('Координатор','Ожидание и паспорт',555,450,230,80);node('Архив','Проверка и запись',995,450,230,80)
    node('План','Сбор ответов',295,265,190,90,'low');node('Симулятор','Сверка плана с World',555,265,260,90)
    node('Полив','Свежесть пробы',48,100,210,90);node('Климат','Своя температура',330,100,225,90)
    node('Монитор','41 разрешённых троек\nВсе данные через Event',835,100,390,110,'monitor')
    arrow([(228,490),(295,490)],both=True);arrow([(485,490),(555,490)])
    arrow([(785,490),(995,490)],both=True);arrow([(675,450),(675,355)],both=True)
    arrow([(555,310),(485,310)],both=True,color=RED)
    arrow([(350,265),(350,220),(153,220),(153,190)],both=True)
    arrow([(440,265),(440,190)],both=True)
    para('Проверка по собственным пробам и состоянию',855,370,350,23,color=GREEN,bold=True)
    footer(5,'Источник: secure/assembly.py, правила последнего допуска и целевая схема')
    # 6. Возраст пробы и независимый климат.
    start('При отказе влажности климат продолжает работать',6,'Сцена sensor: начальный бак 9 л, температура 29 °C')
    fit_image('sensor_tick1.png',48,155,735,460)
    text('Такт',835,552,22,True);text('Проба',944,552,22,True);text('Бак',1100,552,22,True)
    for i,(tick,age,water) in enumerate([('1','3 мин','9 л'),('2','4 мин','9 л'),('3','0 мин','7 л')]):
        y=493-i*69;text(tick,844,y,26);text(age,944,y,26);text(water,1100,y,26,True,color=GREEN)
    para('Такты 1–2: stale, выдачи нет.\nНа такте 3 свежая проба вновь допускает полив.',835,297,380,23)
    para('Вентилятор использует собственное измерение температуры.',835,150,380,21,color=MUTED)
    footer(6,'Источник: secure.jsonl, sensor; кадр Pygame после первого такта')
    # 7. Политика.
    start('Монитор запрещает обход прикладных проверок',7,'41 точных разрешённых троек, запрет по умолчанию')
    node('UI','Команда оператора',48,395,230,115,'low')
    node('Монитор','Проверка source,\ndestination, operation',435,395,355,115,'monitor')
    node('Профили','Разрешённый вход',965,395,265,115)
    arrow([(278,455),(435,455)],both=False);text('cycle_start',292,479,17)
    arrow([(790,455),(965,455)]);text('Разрешено',810,479,18,True,color=GREEN)
    line(48,330,1230,330,color='#D6E0D5',width=1)
    text('Запрещённые запросы от UI',48,285,26,True)
    text('care_plan  в simulator',48,226,25,color=RED)
    text('archive_put  в archive',48,171,25,color=RED)
    para('route_denied\nДоставки нет. Бак, ревизия и архив не меняются.',680,282,500,26,bold=True)
    para('F2 и журнал показывают штатную диагностику отказа.',48,91,1100,22,color=MUTED)
    footer(7,'Источник: политика сборки, route-check.jsonl и интеграционные тесты запрещённых операций')
    # 8. Полный цикл.
    start('Паспорт появляется после подтверждения цикла',8)
    fit_image('02_archive.png',48,118,800,500)
    text('2 л',920,486,62,True,color=GREEN);text('подтверждённый расход',920,445,22)
    text('3 л',920,355,62,True,color=GREEN);text('остаток в баке',920,314,22)
    para('Проверены порядок шагов, статусы и соответствие фактическому расходу.',920,242,300,22)
    para('Точный повтор запроса возвращает прежний результат без повторного полива.',48,95,1150,23,color=MUTED)
    footer(8,'Источник: кадр архива после полного цикла и проверка profile-cycle-archive')
    # 9. Пользовательские возможности реализованной версии.
    start('Новые возможности версии 3.2',9)
    fit_image('38_manual_fan_on.png',48,130,745,470)
    for y,title,body in [
        (562,'Ручная игра','Ты поливаешь и сам решаешь,\nкогда дать пройти времени.'),
        (405,'Реальный вентилятор','Включение и выключение\nменяют температуру грядок.'),
        (247,'Автоматика отдельно','По умолчанию выключена.\nПрактика — отдельный тренажёр.')]:
        text(title,845,y,27,True)
        para(body,845,y-22,375,23)
    footer(9,'Источник: реализованный интерфейс версии 3.2 и тесты пользовательских операций')
    # 10. Доказательства.
    start('Проверки охватывают границы и негативные входы',10)
    text(str(INFO['test_total']),48,497,78,True,color=GREEN);text('автоматических тестов',48,451,29,True)
    text('23 защиты + 17 операций + 15 смены',48,409,17,color=MUTED)
    text('10 практики + 12 ручного управления',48,379,17,color=MUTED)
    groups=[('Измерения','Возраст 0–2 и 3, будущее, NaN, типы, использованная проба'),
            ('Исполнение','Граница резерва, неверный план, независимые шаги'),
            ('Обмен и учёт','Повторы ID, сохранение, полный урожай, потеря и зависание процесса')]
    for i,(title,body) in enumerate(groups):
        y=542-i*138;text(title,520,y,27,True);para(body,520,y-22,670,24)
    text(str(INFO['pygame_frames']),48,295,65,True,color=MUTED);text('кадров Pygame',48,254,26)
    text('7',48,164,65,True,color=MUTED);text('системных файлов без изменений',48,124,23)
    footer(10,'Источник: unittest, check_kit.py, source_manifest.json и кадры автоматического прогона')
    # 11. Честные границы и переход к показу.
    start('Границы решения и показ в приложении',11)
    text('Условия учебной модели',48,545,29,True)
    para('Кооперативные процессы и доверенная среда исполнения.\n\nАтомарные файлы сохраняются локально, общей транзакции при потере питания нет.\n\nСлужбы восстанавливаются после сбоя. Неизвестная команда не повторяется.',48,503,540,25)
    text('Показ по запросу жюри',705,545,29,True)
    para('Ручной полив со старой пробой.\n\nОтказ влажности с работающим вентилятором.\n\nПолный цикл и паспорт в архиве.',705,503,510,25)
    rect(48,105,1170,80,INK);text('START.cmd',74,135,31,True,color='#FFFFFF')
    footer(11,'Источник: допущения комплекта, ограничения реализации и протокол демонстрации')
    c.save()
    speech=(BASE/'speech.md').read_text(encoding='utf-8')
    parts=re.split(r'^## Слайд (\d+) — (\d+) секунд\s*$',speech,flags=re.M)
    speaking={int(parts[i]):{'seconds':int(parts[i+1]),'text':parts[i+2].split('# Возможные вопросы')[0].strip()} for i in range(1,len(parts),3)}
    sources={1:['project/README.md','project/evidence/screenshots/00_workspace.png'],
        2:['project/evidence/logs/starter.jsonl','project/evidence/logs/secure.jsonl'],
        3:['project/src/greenhouse/starter/controller.py','diagrams/as-is.svg'],
        4:['project/student/ANALYSIS.md'],5:['project/src/greenhouse/secure/assembly.py','diagrams/to-be.svg'],
        6:['project/evidence/logs/secure.jsonl','project/evidence/screenshots/sensor_tick1.png'],
        7:['diagrams/policy.csv','project/evidence/logs/route-check.jsonl'],
        8:['project/evidence/screenshots/02_archive.png','project/evidence/logs/profile-cycle-archive.jsonl'],
        9:['project/docs/MANUAL_PLAY.md','project/tests/test_manual.py','project/evidence/screenshots/38_manual_fan_on.png'],
        10:['project/evidence/logs/tests.txt.stderr.txt','project/evidence/logs/kit.txt','release_info.json'],
        11:['project/student/ANALYSIS.md','project/student/DEMO.md']}
    for note in notes:
        note['sources']=sources[note['slide']]
        note['speaker_notes']=speaking[note['slide']]['text']
        note['duration_seconds']=speaking[note['slide']]['seconds']
    assert len(notes)==INFO['presentation_slides']==len(speaking)
    (BASE/'presentation-notes.json').write_text(json.dumps(notes,ensure_ascii=False,indent=2),encoding='utf-8')


def rich(s):
    s=html.escape(s)
    s=re.sub(r'`([^`]+)`',r'<font color="#375A50">\1</font>',s)
    s=re.sub(r'\*\*([^*]+)\*\*',r'<b>\1</b>',s)
    s=re.sub(r'\[([^]]+)\]\(([^)]+)\)',r'\1 (\2)',s)
    return s


def build_report():
    styles={
        'body':ParagraphStyle('body',fontName='Arial',fontSize=9.7,leading=14,spaceAfter=7,textColor=HexColor(INK)),
        'h1':ParagraphStyle('h1',fontName='Arial-Bold',fontSize=21,leading=26,spaceAfter=16,spaceBefore=10,keepWithNext=True,textColor=HexColor(INK)),
        'h2':ParagraphStyle('h2',fontName='Arial-Bold',fontSize=14,leading=18,spaceAfter=10,spaceBefore=16,keepWithNext=True,textColor=HexColor(INK)),
        'h3':ParagraphStyle('h3',fontName='Arial-Bold',fontSize=11,leading=15,spaceAfter=7,spaceBefore=12,keepWithNext=True,textColor=HexColor(INK)),
        'cell':ParagraphStyle('cell',fontName='Arial',fontSize=7.6,leading=10.4,textColor=HexColor(INK),splitLongWords=True),
        'head':ParagraphStyle('head',fontName='Arial-Bold',fontSize=7.8,leading=10.6,textColor=white),
        'code':ParagraphStyle('code',fontName='Arial',fontSize=8,leading=11,backColor=HexColor('#EFF2ED'),spaceAfter=5),
    }
    flow=[Paragraph('Автономная смена',styles['h1']),Paragraph('Анализ, архитектура, политика безопасности и протокол испытаний',styles['h2']),
          Paragraph('Учебная теплица. Выполненное решение secure 3.2, 13 декабря 2026 года.',styles['body']),Spacer(1,14)]
    flow.append(Paragraph(f"Результат: {INFO['scenario_secure_passed']} из {INFO['scenario_total']} выданных сценариев и {INFO['test_total']} автоматических тестов проходят. Исходная сборка сохранена для сравнения. Семь файлов src/system, config.py и сценарии побайтно сохранены.",styles['body']))
    flow.append(Paragraph('Состав отчёта',styles['h2']))
    for s in ['1. Возможности версии 3.2 и руководство пользователя','2. Концепция безопасности и риски','3. Исходная и целевая архитектура','4. Протокол испытаний и трассировка целей','5. Полный список разрешённых маршрутов','6. Приложение: пять векторных схем']:
        flow.append(Paragraph(s,styles['body']))
    flow.append(Paragraph('Имена команды и участников не добавлялись: этих данных нет в исходных материалах. Внешняя регистрация и отправка материалов не выполнялись.',styles['body']))
    def add_md(path):
        lines=path.read_text(encoding='utf-8').splitlines();i=0;code=False
        while i<len(lines):
            s=lines[i].strip()
            if not s:i+=1;continue
            if s.startswith('```'):code=not code;i+=1;continue
            if code:flow.append(Paragraph(rich(s),styles['code']));i+=1;continue
            if s.startswith('|') and i+1<len(lines) and re.match(r'^\|[\-: |]+\|$',lines[i+1].strip()):
                rows=[];j=i
                while j<len(lines) and lines[j].strip().startswith('|'):
                    raw=lines[j].strip()
                    if not re.match(r'^\|[\-: |]+\|$',raw):rows.append([cell.strip() for cell in raw.strip('|').split('|')])
                    j+=1
                count=len(rows[0]);width=499
                if count==2:weights=[.27,.73]
                elif count==3:weights=[.2,.35,.45]
                elif count==4:weights=[.18,.25,.28,.29]
                elif count==5:weights=[.1,.24,.2,.26,.2]
                elif count==6:weights=[.13,.14,.18,.17,.3,.08]
                else:weights=[1/count]*count
                if count==4 and rows[0][-1]=='Итог':weights=[.2,.36,.36,.08]
                cells=[[Paragraph(rich(cell),styles['head'] if k==0 else styles['cell']) for cell in row] for k,row in enumerate(rows)]
                table=Table(cells,colWidths=[width*w for w in weights],repeatRows=1,hAlign='LEFT')
                table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),HexColor(INK)),('ROWBACKGROUNDS',(0,1),(-1,-1),[white,HexColor('#F0F4EF')]),
                                           ('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),
                                           ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),('LINEBELOW',(0,0),(-1,0),.5,HexColor(INK))]))
                flow.extend([table,Spacer(1,10)]);i=j;continue
            style='h1' if s.startswith('# ') else 'h2' if s.startswith('## ') else 'h3' if s.startswith('### ') else 'body'
            s=re.sub(r'^#{1,3}\s+','',s)
            flow.append(Paragraph(rich(s),styles[style]));i+=1
    for p in [PROJECT/'docs/USER_GUIDE.md',PROJECT/'docs/MANUAL_PLAY.md',PROJECT/'docs/MISSION.md',PROJECT/'docs/PRACTICE.md',PROJECT/'student/ANALYSIS.md',PROJECT/'student/DESIGN.md',PROJECT/'student/DEMO.md',BASE/'diagrams/policy.md']:
        flow.append(PageBreak());add_md(p)
    def footer(c,doc):
        c.setFont('Arial',8);c.setFillColor(HexColor(MUTED));c.drawString(48,27,'Автономная смена, secure 3.2');c.drawRightString(A4[0]-48,27,str(doc.page))
    draft=WORK/'report-body.pdf'
    doc=SimpleDocTemplate(str(draft),pagesize=A4,rightMargin=48,leftMargin=48,topMargin=42,bottomMargin=48,
                          title='Отчёт по системе управления теплицей',author='Учебное решение')
    doc.build(flow,onFirstPage=footer,onLaterPages=footer)
    writer=PdfWriter()
    for path in [draft,*[BASE/'diagrams'/f'{name}.pdf' for name in ('as-is','to-be','routing','sequence-normal','sequence-negative')]]:
        writer.append(str(path))
    writer.add_metadata({'/Title':'Автономная смена: отчёт и схемы','/Author':'Учебное решение'})
    with (BASE/'report.pdf').open('wb') as f:writer.write(f)


if __name__=='__main__':
    build_deck();build_report()
    for path in [BASE/'presentation_3.2.pdf',BASE/'report.pdf']:
        reader=PdfReader(path)
        print(path.name,'pages:',len(reader.pages),'bytes:',path.stat().st_size)
        assert all(page.extract_text().strip() for page in reader.pages)
