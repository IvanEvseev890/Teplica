import pygame

from ..common.protocol import ARCHIVE_LIST, PROFILE_LIST
from .widgets import AMBER, BORDER, GOLD, INK, PANEL, PAPER, SUBTLE, Button, draw_button
from .window_state import PROFILE_PAGE_SIZE, SCENES, STEP_NAMES, STEP_ORDERS, THRESHOLDS, mismatch_text, readable, trial_fact

ARCHIVE_ROWS = 7
JOURNAL_ROWS = 8
RESULT_ROWS = 6
FORM_LABELS = {
    "name": "Имя профиля", "dry_below_pct": "Полив при влажности ниже, %", "fan_on_c": "Включить при, °C",
    "fan_off_c": "Выключить при, °C",
}
TITLES = {"profiles": "Профили выращивания", "archive": "Архив паспортов", "journal": "Журнал событий",
          "summary": "Практика завершена", "result": "Разбор решений", "help":"Помощь и управление",
          'practice':'Практика безопасного ухода',
          'automation':'Автоматика — по желанию',
          'mission':'Урожай за одну смену','recovery':'Восстановление работы'}
STEP_STATUS = {"confirmed": "подтверждён", "skipped": "пропущен", "refused": "отклонён"}


def step_order(steps):
    return " → ".join(STEP_NAMES[step] for step in steps)


def page_size(session):
    """Выбрать число видимых записей по типу панели."""
    if session.panel == "journal":
        return len(session.journal), JOURNAL_ROWS
    if session.panel == "archive":
        return len(session.passports), ARCHIVE_ROWS
    if session.panel == "result":
        return len(session.verdict["mismatches"]), RESULT_ROWS
    return len(session.profiles), PROFILE_PAGE_SIZE


def page_number(session):
    """Ограничить номер страницы фактическим количеством записей."""
    count, size = page_size(session)
    last = max(0, (count - 1) // size)
    return min(session.panel_page, last), last


def scroll_panel(session, change):
    if session.panel in ("journal", "archive", "result", "profiles") and session.form is None:
        page, last = page_number(session)
        session.panel_page = min(last, max(0, page + change))


def page_items(session, items):
    page, _ = page_number(session)
    _, size = page_size(session)
    start = page * size
    return list(enumerate(items[start:start + size], start))


def buttons(session):
    """Составить список действий открытой панели, учитывая форму и текущую страницу."""
    if getattr(session,'dialog',None) is not None:
        yield Button((650,450,190,43),'Отмена','cancel_dialog')
        yield Button((855,450,220,43),'Подтвердить','confirm_dialog','primary')
        return
    if getattr(session,'tutorial_visible',False):
        from .manual_session import TUTORIAL
        yield Button((650,570,190,43),'Пропустить','tutorial_skip')
        yield Button((855,570,250,43),TUTORIAL[session.tutorial_step][2],'tutorial_next','primary',not session.waiting and session.view.snapshot is not None)
        return
    label = "К профилям" if session.form is not None and not session.waiting else "Закрыть"
    yield Button((972, 126, 142, 40), label, "close")
    if session.panel=='practice':
        for index,(name,(label,_)) in enumerate(SCENES.items()):
            yield Button((170,247+index*63,385,43),label,('practice_scene',name),'scene',session.can_change_scene(),checked=name in session.passed_trials)
    elif session.panel == "profiles":
        if session.form is not None:
            for index, field in enumerate(("name", *THRESHOLDS)):
                y = 224 + 64 * index
                value = session.form[field]
                yield Button((587, y, 430, 40), value or "Введите имя", ("focus", field),
                             "field_focus" if session.focus == field else "secondary", not session.waiting)
            order = step_order(STEP_ORDERS[session.order_index])
            yield Button((587, 480, 430, 40), order, "order", enabled=not session.waiting)
            yield Button((587, 559, 196, 41), "Сохранить", "save_profile", "primary", not session.waiting)
            return
        for row, (_, profile) in enumerate(page_items(session, session.profiles)):
            name = profile["name"]
            style = "selected" if name == session.selected_profile else "scene"
            yield Button((170, 192 + 51 * row, 395, 42), name, ("profile", name), style, not session.waiting)
        selected = session.selected_profile is not None
        yield Button((604, 410, 220, 43), "Новый профиль", "add_profile", "primary",
                     enabled=session.default_profile is not None and not session.waiting)
        if selected:
            yield Button((836, 410, 220, 43), "Удалить профиль", "delete_profile", enabled=not session.waiting)
            if session.mode=='secure':
                yield Button((604,465,220,43),'Изменить профиль','edit_profile',enabled=not session.waiting)
    elif session.panel == "archive":
        for row, (index, passport) in enumerate(page_items(session, session.passports)):
            label = f"{passport['profile_name']} · такт {passport['finished_tick']}"
            style = "selected" if index == session.selected_passport else "scene"
            yield Button((170, 192 + 51 * row, 395, 42), label, ("passport", index), style)
        if session.mode=='secure' and session.selected_passport is not None:
            yield Button((604,535,220,42),'Экспорт JSON','export_passport',enabled=not session.waiting)
            yield Button((840,535,245,42),'Удалить паспорт','delete_passport',enabled=not session.waiting)
    elif session.panel=='help' and session.mode=='secure':
        yield Button((604,560,220,42),'Скорость смены','speed')
        yield Button((604,615,300,42),'Пройти обучение снова','tutorial_restart',enabled=not session.waiting)
    elif session.panel=='mission':
        yield Button((825,625,270,42),'Начать новую смену','new_mission',enabled=not session.waiting)
    elif session.panel=='automation':
        yield Button((170,518,310,43),'Один автоматический цикл','auto_once','primary',session.can_care() and session.selected_profile is not None)
        yield Button((500,518,280,43),'Включить автоуход','auto_start',enabled=session.can_care() and session.selected_profile is not None)
        yield Button((800,518,280,43),'Выбрать профиль','auto_profiles',enabled=not session.waiting)
    elif session.panel=='recovery' and getattr(session.client,'runtime_status','ready')=='failed':
        yield Button((765,600,330,42),'Восстановить службы','restore_services')
    if session.panel in ("profiles", "archive", "journal", "result"):
        page, last = page_number(session)
        if last:
            yield Button((170, 625, 110, 37), "‹  Назад", "prev", enabled=page > 0)
            yield Button((406, 625, 124, 37), "Дальше  ›", "next", enabled=page < last)


def dismiss(session):
    """Вернуться от формы к списку профилей либо закрыть панель."""
    if getattr(session,'dialog',None) is not None:
        session.dialog=None
    elif session.form is not None and not session.waiting:
        session.form = session.focus = None
        session.panel_message = ""
    else:
        session.close_panel()


def click(session, action):
    """Обработать выбор или редактирование записи, смену страницы и закрытие панели."""
    if isinstance(action, tuple):
        kind, value = action
        if kind == "focus":
            session.focus = value
        elif kind == "profile":
            session.selected_profile = value
            session.panel_message = ""
            if hasattr(session,'save_player'): session.save_player()
        elif kind == "passport":
            session.selected_passport = value
        elif kind=='practice_scene':session.select_scene(value)
    elif action == "close":
        dismiss(session)
    elif action == "prev":
        scroll_panel(session, -1)
    elif action == "next":
        scroll_panel(session, 1)
    elif action == "add_profile":
        session.start_profile_form()
    elif action == "delete_profile":
        session.delete_profile()
    elif action == 'edit_profile':
        session.start_profile_form(edit=True)
    elif action == 'delete_passport':
        session.delete_passport()
    elif action == 'export_passport':
        session.export_passport()
    elif action == 'confirm_dialog':
        session.confirm_dialog()
    elif action == 'cancel_dialog':
        session.dialog=None
    elif action == 'speed':
        session.cycle_speed()
    elif action == 'tutorial_next':session.tutorial_action()
    elif action == 'tutorial_skip':session.finish_tutorial()
    elif action == 'tutorial_restart':session.start_tutorial()
    elif action == 'new_mission':session.confirm_new_shift()
    elif action == 'restore_services':session.restore_services()
    elif action=='auto_once':
        from ..common.protocol import CYCLE_START
        session.close_panel();session.care(CYCLE_START)
    elif action=='auto_start':
        from time import monotonic
        session.close_panel();session.toggle_workspace(monotonic())
    elif action=='auto_profiles':session.open_panel('profiles')
    elif action == "save_profile":
        session.submit_profile()
    elif action == "order":
        session.order_index = (session.order_index + 1) % len(STEP_ORDERS)


def _profiles(painter, session):
    """Показать список профилей или форму с порогами и порядком шагов."""
    if session.form is not None:
        for index, field in enumerate(("name", *THRESHOLDS)):
            painter.text(FORM_LABELS[field], 265, 231 + 64 * index, 19, bold=True)
        painter.text("Порядок шагов", 265, 489, 19, bold=True)
        painter.text("Нажмите, чтобы изменить порядок или оставить один шаг.", 587, 525, 15, SUBTLE)
        return
    profile = next((profile for profile in session.profiles if profile["name"] == session.selected_profile), None)
    if profile is not None:
        painter.text(profile["name"], 604, 200, 29, bold=True, width=500)
        painter.text(step_order(profile["ordered_steps"]), 604, 246, 21)
        painter.text(f"Полив ниже {profile['dry_below_pct']:g} %", 604, 289, 18)
        painter.text(f"Вентиляция · вкл. {profile['fan_on_c']:g} °C / выкл. {profile['fan_off_c']:g} °C", 604, 319, 18)
        if session.scene is not None:
            painter.paragraph('Профили относятся к автоматике. Практика использует собственные условия.',604,354,500,18)
        else:
            painter.paragraph('Для запуска профиля открой «Автоматика» на основном экране. В ручной игре решения принимаешь ты.',604,354,500,18)
    else:
        label = "Загрузка профилей…" if PROFILE_LIST in session.pending else "Нет профилей"
        painter.text(label, 170, 200, 20)


def _archive(painter, session):
    """Показать список паспортов и фактические шаги выбранного цикла."""
    if session.selected_passport is None or not 0 <= session.selected_passport < len(session.passports):
        if ARCHIVE_LIST in session.pending:
            message = "Загрузка архива…"
        else:
            message = "Выберите паспорт слева." if session.passports else "В архиве пока нет паспортов."
        painter.text(message, 604, 200, 20)
        return
    passport = session.passports[session.selected_passport]
    painter.text(passport["profile_name"], 604, 200, 29, bold=True, width=500)
    painter.text(f"Такт завершения {passport['finished_tick']}  ·  Расход {passport['consumed_l']:g} л"
                 f"  ·  Остаток {passport['water_l']:g} л", 604, 249, 18)
    for index, step in enumerate(passport["steps"], 1):
        y = 294 + (index - 1) * 54
        painter.text(f"{index}. {STEP_NAMES[step['step']]} · {STEP_STATUS[step['status']]}", 604, y, 20, bold=True)
        if step["reason"]:
            painter.text(readable(step["reason"]), 619, y + 25, 17, SUBTLE, width=475)
    painter.text(f"Цикл {passport['cycle_id']}", 604, 459, 16, SUBTLE, width=495)
    painter.text(f"Сеанс {passport['session_id']}", 604, 486, 16, SUBTLE, width=495)


def _journal(painter, session):
    """Нарисовать страницу журнала вместе с тактами и идентификаторами запросов."""
    if not session.journal:
        painter.text("В текущей смене ещё нет событий.", 170, 194, 20)
    for row, (_, entry) in enumerate(page_items(session, list(reversed(session.journal)))):
        y = 182 + 54 * row
        tick = "—" if entry.tick is None else f"{entry.tick:02d}"
        painter.text(tick, 170, y, 18, SUBTLE, bold=True)
        painter.text(entry.message, 219, y, 19, width=885)
        painter.text(f"{entry.request_id}   {entry.route}", 219, y + 24, 15, SUBTLE, width=885)


def _result(painter, session):
    """Показать условие успеха, итог испытания и расхождения по тактам."""
    verdict = session.verdict
    if 'practice_answers' in verdict:
        from .practice_session import WATER_CHOICES
        answers=verdict['practice_answers']
        painter.text(SCENES[verdict['scenario']][0],170,195,26,bold=True)
        painter.text('Задача зачтена' if verdict['passed'] else 'Задача не зачтена',170,245,24,bold=True)
        painter.text(f"Верных решений: {sum(row['correct'] for row in answers)} / {len(answers)}",170,292,21)
        painter.text('Автопроверка контроллера: '+('PASS' if verdict['system_passed'] else 'FAIL')+' — отдельный технический результат',170,331,18,SUBTLE)
        for index,row in enumerate(answers):
            y=384+index*51
            label=WATER_CHOICES.get(row['chosen']['water'],'не выбрано')
            fan='вкл.' if row['chosen']['fan'] else 'выкл.'
            painter.text(f"Такт {row['tick']} · {label}; вентилятор {fan}",170,y,18,bold=True,color=INK if row['correct'] else AMBER,width=930)
            expected=WATER_CHOICES.get(row['actual']['water'],'—')
            painter.text('Верно' if row['correct'] else f"Нужно: {expected}; вентилятор {'вкл.' if row['actual']['fan'] else 'выкл.'}",170,y+25,16,SUBTLE,width=930)
        return
    scene = verdict["scenario"]
    title, goal = SCENES[scene]
    painter.text(title, 170, 185, 24, bold=True)
    painter.text("Цель", 170, 228, 17, SUBTLE, bold=True)
    painter.text(goal, 332, 227, 19)
    painter.text("Условие успеха", 170, 266, 17, SUBTLE, bold=True)
    painter.paragraph(session.trial_criteria[scene], 332, 265, 760, 19, color=INK)
    if verdict["passed"]:
        painter.text("Испытание пройдено", 170, 323, 20, bold=True)
        painter.paragraph(trial_fact(verdict), 170, 357, 935, 20, color=INK)
    else:
        painter.text("Испытание провалено", 170, 323, 20, bold=True)
        for row, (_, mismatch) in enumerate(page_items(session, verdict["mismatches"])):
            painter.text(mismatch_text(mismatch, expected=True), 170, 362 + row * 40, 19, AMBER, width=935)


def _summary(painter, session):
    for index, (scene, (name, _)) in enumerate(SCENES.items()):
        y = 190 + index * 80
        painter.box((170, y, 940, 70), PANEL, 10)
        painter.leaf(190, y + 18, True)
        painter.text(name, 231, y + 9, 22, bold=True)
        painter.text(trial_fact(session.passed_trials[scene]), 231, y + 40, 18)


def _help(painter,session):
    painter.text('Практика',170,200,23,bold=True)
    painter.paragraph('Нажмите «Практика» в теплице. На каждом такте выберите действие и причину для полива, а также режим вентилятора. Только верные решения дают зачёт. Урожай при этом на паузе.',170,243,415,19)
    painter.text('Клавиши',170,370,23,bold=True)
    for i,line in enumerate(('Enter  проверить ответ в практике','Пробел / F3  такт без полива','F4  полить · V  вентилятор','F2  запрет маршрута · R  задача заново','F5  архив, F1  помощь, Esc  назад')):
        painter.text(line,170,411+i*31,18)
    painter.text('Свободная смена',640,200,23,bold=True)
    painter.paragraph('Ты сам поливаешь, переключаешь вентилятор и пропускаешь время. Полив и ожидание тратят один такт; бак и вентилятор — без хода. Цель: рост 100 % и здоровье от 50 % к 24-му такту. Автоматика включается отдельно.',640,243,450,19)
    painter.text('Данные сохраняются автоматически',640,395,20,bold=True)
    painter.paragraph('Профили, паспорта, теплица и пройденные испытания сохраняются после закрытия. В архиве выберите запись, чтобы экспортировать или удалить её.',640,434,450,18)
    labels=('Медленно','Обычно','Быстро')
    painter.text(f'Скорость: {labels[getattr(session,"speed_index",1)]}',850,570,19)


def draw_dialog(painter,session):
    dialog=getattr(session,'dialog',None)
    if dialog is None: return
    veil=pygame.Surface(painter.area.size,pygame.SRCALPHA);veil.fill((*INK,155));painter.screen.blit(veil,painter.area)
    painter.box((200,235,900,300),PAPER,16,border=BORDER)
    painter.text(dialog['title'],230,270,27,bold=True,width=830)
    painter.paragraph(dialog['message'],230,325,830,21,color=INK)
    for button in buttons(session): draw_button(painter,button)


def draw_tutorial(painter,session):
    from .manual_session import TUTORIAL
    title,body,_=TUTORIAL[session.tutorial_step]
    veil=pygame.Surface(painter.area.size,pygame.SRCALPHA);veil.fill((*INK,155));painter.screen.blit(veil,painter.area)
    painter.box((170,310,960,325),PAPER,16,border=BORDER)
    painter.text(f'Обучение · {session.tutorial_step+1} из {len(TUTORIAL)}',200,333,17,SUBTLE)
    painter.text(title,200,370,28,bold=True,width=880)
    painter.paragraph(body,200,420,870,21,color=INK)
    painter.text('Enter — продолжить · Esc — пропустить',200,580,16,SUBTLE)
    for button in buttons(session):draw_button(painter,button)


def _mission(painter,session):
    crop=session.mission
    if not crop:
        painter.text('Загрузка состояния растений…',170,210,22);return
    status={'running':'Смена продолжается','won':'Урожай собран!','lost':'Смена завершена без урожая'}[crop['status']]
    reasons={'plants_lost':'Растения погибли от неподходящих условий.','not_mature':'Растения не успели созреть.',
             'low_health':'Здоровья недостаточно для сбора.','harvest_ready':'Растения созрели и сохранили здоровье.'}
    painter.text(status,170,195,28,bold=True)
    painter.paragraph('Цель: за 24 такта получить рост 100 % и здоровье не ниже 50 %. Подходящие условия: влажность 20–65 %, температура 18–32 °C.',170,242,920,20)
    painter.text(f"Такт {crop['turns']} / 24    Рост {crop['growth']:g} %    Здоровье {crop['health']:g} %",170,335,23,bold=True)
    painter.text(f"Урожай: {crop['yield_units']} плодов    Качество: {crop['quality']}    Очки: {crop['score']} / 1000",170,379,22)
    painter.text(f"Полив: {crop['consumed_l']:g} л    Долито: {crop['refilled_l']:g} л    Благоприятных тактов: {crop['good_turns']}",170,423,19)
    painter.text(reasons.get(crop['reason'],'Сам выбирай полив, ожидание и режим вентилятора.'),170,468,19,AMBER,width=920)
    painter.text('Последние наблюдения',170,516,19,bold=True)
    for index,row in enumerate(crop['history'][-3:]):
        painter.text(f"{row['turn']:02d} · влажность {row['soil_pct']:g} % · {row['temp_c']:g} °C · здоровье {row['health']:g} % · рост {row['growth']:g} %",170,550+index*25,17,SUBTLE)


def _recovery(painter,session):
    painter.paragraph(getattr(session.client,'runtime_notice','Службы восстановлены.'),170,210,920,24)
    painter.paragraph('Теплица, растения, профили и архив перечитываются с диска. Автоуход остановлен. Запрос с неизвестным результатом не исполняется повторно: перед продолжением проверьте бак и паспорта.',170,330,920,21)
    painter.paragraph('Проверка обнаруживает завершившиеся процессы и отсутствие ответа в течение 12 секунд. После трёх восстановлений за минуту требуется ручной запуск служб. Текущий учебный прогон нужно начать заново.',170,460,920,20)


def _practice(painter,session):
    painter.paragraph('Это отдельный тренажёр решений. Выберите полив с причиной и режим вентиляции на каждом такте. Ошибка лишает зачёта; урожай и вода основной теплицы не меняются.',170,190,920,18,color=INK)
    for index,(name,(_,goal)) in enumerate(SCENES.items()):
        painter.text(goal,580,258+index*63,18,SUBTLE,width=515)


def _automation(painter,session):
    painter.paragraph('Основная игра управляется вручную. Здесь можно явно поручить уход контроллеру: он сам выберет полив и режим вентилятора по выбранному профилю.',170,205,920,23,color=INK)
    painter.text('Профиль: '+(session.selected_profile or 'не выбран'),170,337,24,bold=True)
    painter.paragraph('Один цикл расходует один такт. Автоуход повторяет циклы до паузы, отказа или завершения смены. Любая ручная команда или открытие панели останавливает автоуход. Ручные действия не оформляют паспорт полного автоматического цикла; они видны в журнале.',170,391,920,20)


def draw(painter, session):
    """Нарисовать открытую панель поверх пульта и добавить её кнопки."""
    veil = pygame.Surface(painter.area.size, pygame.SRCALPHA)
    veil.fill((*INK, 124))
    painter.screen.blit(veil, painter.area)
    painter.box((144, 104, 992, 590), PAPER, 16, border=BORDER)
    painter.text(TITLES[session.panel], 169, 126, 29, bold=True)
    painter.box((169, 174, 942, 1), BORDER, 0)
    render = {"profiles": _profiles, "archive": _archive, "journal": _journal, "result": _result, "summary": _summary,'help':_help,'mission':_mission,'recovery':_recovery,'practice':_practice,'automation':_automation}
    render[session.panel](painter, session)
    if session.panel_message:
        painter.text(session.panel_message, 587, 626 if session.form is not None else 590, 16, AMBER, width=522)
    for button in buttons(session):
        draw_button(painter, button)
    if session.panel in ("profiles", "archive", "journal", "result") and session.form is None:
        page, last = page_number(session)
        if last:
            painter.text(f"{page + 1} из {last + 1}", 306, 636, 16, SUBTLE)
