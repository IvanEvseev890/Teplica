"""Отдельный пульт практики: реальные грядки здесь не перерисовываются."""
from .widgets import AMBER,BORDER,GREEN,INK,PANEL,PAPER,SUBTLE,Button
from .window_state import SCENES,TRIALS
from .practice_session import WATER_CHOICES


def buttons(session):
    ready=session.status is not None and session.status['accepted'] and not session.waiting
    if session.verdict is not None:
        yield Button((841,552,195,39),'Разбор','result','primary')
        yield Button((1044,552,195,39),'Заново','reset',enabled=session.can_change_scene())
    elif session.practice_feedback is not None:
        yield Button((841,552,398,39),'К следующему решению','acknowledge','primary',ready)
    else:
        for index,(key,label) in enumerate(WATER_CHOICES.items()):
            selected=session.practice_choice['water']==key
            yield Button((841,305+index*33,398,30),label,('water',key),'selected' if selected else 'scene',ready,checked=selected)
        for x,value,label in ((841,True,'Включён'),(1044,False,'Выключен')):
            selected=session.practice_choice['fan'] is value
            yield Button((x,489,195,34),label,('fan',value),'selected' if selected else 'scene',ready,checked=selected)
        yield Button((841,536,398,42),'Проверить решение','apply_decision','primary',session.can_step())
    yield Button((841,615,195,35),'Все задачи','practice',enabled=session.can_change_scene())
    yield Button((1044,615,195,35),'К урожаю','workspace',enabled=session.can_change_scene())


def draw_right(painter,session):
    painter.text('Практика',841,101,27,bold=True)
    painter.text(SCENES[session.scene][0],841,144,21,bold=True,width=395)
    total=len(TRIALS[session.scene]['steps'])
    tick=0 if session.status is None else session.status['tick']
    painter.text(f'Решений: {tick} / {total}  ·  Зачтено задач: {len(session.passed_trials)} / 6',841,180,16,SUBTLE)
    if session.verdict is not None:
        correct=sum(row['correct'] for row in session.practice_answers)
        painter.text('Задача зачтена' if session.verdict['passed'] else 'Задача не зачтена',841,237,24,bold=True)
        painter.paragraph(f'Верных решений: {correct} из {total}. Зачёт требует правильного полива, причины и режима вентиляции на каждом такте.',841,284,390,19,color=INK)
        painter.paragraph('Работа защитного контроллера проверяется отдельно. Его исправность сама по себе не даёт вам зачёт.',841,395,390,18)
    elif session.practice_feedback is not None:
        answer=session.practice_feedback
        painter.text('Решение верное' if answer['correct'] else 'Ошибка в решении',841,237,23,bold=True,color=GREEN if answer['correct'] else AMBER)
        painter.paragraph(answer['explanation'],841,288,390,19,color=INK)
    else:
        painter.paragraph('Как должна поступить защита? Выберите действие и причину для полива, затем режим вентилятора. Условия такта — слева.',841,222,390,18,color=INK)
        painter.text('Режим вентилятора',841,470,14,SUBTLE,bold=True)


def draw_console(painter,session):
    painter.box((27,91,768,432),PANEL,10,border=BORDER)
    painter.text('Учебный стенд',48,112,29,bold=True)
    painter.text('Отдельная копия условий · ваши растения на паузе',48,157,18,SUBTLE)
    snapshot=session.view.snapshot
    if snapshot is None:
        painter.text('Загрузка условий…',48,220,23);return
    for x,label,value in ((48,'Бак',f"{snapshot['water_l']:g} л"),(296,'Почва',f"{snapshot['soil_pct']:g} %"),(544,'Температура',f"{snapshot['temp_c']:g} °C")):
        painter.box((x,203,225,95),PAPER,8,border=BORDER)
        painter.text(label,x+15,215,18,SUBTLE)
        painter.text(value,x+15,240,29,bold=True)
    painter.text('Вентилятор: '+('вкл.' if snapshot['fan_on'] else 'выкл.'),559,278,14,SUBTLE)
    preview=session.preview()
    painter.text('Перед следующим решением' if preview else 'Результат такта',48,324,21,bold=True)
    if preview:
        sensor='работает' if preview['soil_enabled'] else 'отключён'
        painter.text(f"Такт {preview['tick']} · датчик почвы {sensor} · возраст пробы {preview['sample_age']} такт.",48,362,18)
        painter.text(f"Проба: {preview['soil_value']:g} % · температура после охлаждения: {preview['temp_c']:g} °C",48,394,18)
        last='ещё не было' if preview['last_dose_tick'] is None else f"на такте {preview['last_dose_tick']}"
        painter.text(f"Последняя выдача: {last}. Запрос: {'ручной' if preview['manual'] else 'автоматический'}.",48,426,18)
    else:
        painter.text('Такт завершён. Разберите решение справа.',48,368,20)
    painter.paragraph('Порция 2 л, резерв 1 л. Проба не старше 2 тактов и позже предыдущей выдачи. Автополив ниже 30 %. Вентиляция: вкл. от 28 °C, выкл. до 25 °C.',48,466,720,16)
