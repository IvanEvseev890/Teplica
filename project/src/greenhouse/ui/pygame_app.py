from time import monotonic

import pygame

from ..common.protocol import CYCLE_START, IRRIGATION_REQUEST, SNAPSHOT_REQUEST, UNKNOWN_OPERATION, TANK_REFILL
from . import panels,practice_ui
from .camera import CameraRenderer
from .widgets import AMBER, BACKGROUND, BORDER, GOLD, GREEN, INK, PANEL, PAPER, SUBTLE, WINDOW_SIZE, Button, Painter, draw_button
from .window_state import SCENES, THRESHOLDS
from .manual_session import ManualSession as WindowSession

CAMERA_RECT = (27, 91, 768, 432)
EVENTS_PER_FRAME = 32


def viewport(size):
    """Рассчитать область сцены с сохранением пропорций при изменении размера окна."""
    width, height = size
    scale = min(width / WINDOW_SIZE[0], height / WINDOW_SIZE[1])
    fitted = (round(WINDOW_SIZE[0] * scale), round(WINDOW_SIZE[1] * scale))
    return pygame.Rect((width - fitted[0]) // 2, (height - fitted[1]) // 2, *fitted)


def logical_position(position, area):
    """Перевести координаты мыши из окна в координаты макета."""
    if not area.collidepoint(position):
        return None
    return ((position[0] - area.left) * WINDOW_SIZE[0] // area.width,
            (position[1] - area.top) * WINDOW_SIZE[1] // area.height)


def buttons(session):
    """Сформировать кнопки пульта и их доступность для текущего состояния сеанса."""
    yield Button((485,20,105,35),'Помощь','help')
    yield Button((701, 20, 111, 35), "Профили", "profiles")
    yield Button((821, 20, 80, 35), "Архив", "archive")
    yield Button((910, 20, 135, 35), "Новая смена", "new_shift", enabled=session.scene is None and session.can_change_scene())

    if session.scene is not None:
        yield from practice_ui.buttons(session)
    else:
        yield Button((1044,101,195,37),'Практика','practice',enabled=session.can_change_scene())
        snapshot = session.view.snapshot
        if session.mode=='secure':
            yield Button((841,459,398,44),'Следующий такт · без полива','manual_wait','primary',session.can_care())
            yield Button((841,513,195,39),'Полить 2 л',IRRIGATION_REQUEST,enabled=session.can_care())
            yield Button((1044,513,195,39),'Пополнить бак',TANK_REFILL,enabled=session.can_care())
            fan=bool(snapshot and snapshot['fan_on'])
            yield Button((841,560,398,39),'Выключить вентилятор' if fan else 'Включить вентилятор','manual_fan',enabled=session.can_care())
            yield Button((1044,618,195,38),'Остановить авто' if session.workspace_auto else 'Автоматика','stop_auto' if session.workspace_auto else 'automation',enabled=not session.waiting)
        else:
            yield Button((841,459,398,44),'Запустить цикл',CYCLE_START,'primary',session.can_care() and session.selected_profile is not None)
            yield Button((841,513,398,39),'Ручной полив',IRRIGATION_REQUEST,enabled=session.can_care())
    if session.scene is None and session.mode=='secure' and session.mission and not session.connection_problem and getattr(session.client,'runtime_status','ready')=='ready':
        yield Button((841,618,195,38),'Итоги смены' if session.mission_finished else 'Цель смены','mission')
    elif len(session.passed_trials) == len(SCENES) and not session.connection_problem:
        yield Button((841, 618, 398, 38), "Практика завершена · Итоги", "summary")
    yield Button((34, 714, 233, 43), "Журнал событий  ›", "journal")
    if session.connection_problem:
        yield Button((841,618,398,38),'Повторить запрос','retry')
    if getattr(session.client,'runtime_status','ready')=='failed':
        yield Button((841,618,398,38),'Восстановить службы','restore_services')


def _cards(painter, snapshot, *, actual_soil=False):
    """Нарисовать карточки измерений и оборудования по опубликованному снимку."""
    values = ["—", "—", "—"]
    details = ["Показание термометра", "Последняя проба", "Остаток в баке"]
    warning = False
    if snapshot is not None:
        readings = snapshot["measurements"]
        temperature, soil = readings.get("temperature"), readings.get("soil")
        if temperature is not None:
            values[0] = f"{temperature['value']:g} °C"
            details[0] = f"Возраст пробы · {temperature['age_ticks']} мин"
        if soil is not None:
            values[1] = f"{soil['value']:g} %"
            details[1] = f"Возраст пробы · {soil['age_ticks']} мин"
            if actual_soil:
                values[1]=f"{snapshot['soil_pct']:g} %"
                details[1]=f"Проба {soil['value']:g} % · {soil['age_ticks']} такт."
        warning = soil is None or not 0 <= soil["age_ticks"] <= snapshot["max_sample_age_ticks"]
        values[2] = f"{snapshot['water_l']:g} л"
        details[2] = f"Резерв {snapshot['reserve_l']:g} л из {snapshot['capacity_l']:g} л"

    for index, name in enumerate(("Температура", "Влажность почвы" if actual_soil else 'Проба влажности', "Вода в баке")):
        x = 27 + 259 * index
        alert = index == 1 and warning
        painter.box((x, 535, 250, 126), GOLD if alert else PANEL, 10)
        painter.text(name, x + 17, 547, 18, bold=True)
        painter.text(values[index], x + 17, 575, 36, bold=True)
        painter.text(details[index], x + 17, 630, 15, AMBER if alert else SUBTLE)
        if alert:
            painter.text("Нет свежих данных", x + 17, 609, 15, AMBER, bold=True)


def _trials(painter, session):
    """Нарисовать прогресс смены, цель и итог выбранного испытания."""
    painter.box((817, 80, 447, 594), PAPER, 15, border=BORDER)
    if session.scene is not None:
        practice_ui.draw_right(painter,session)
        return
    else:
        painter.text('Моя теплица',841,101,27,bold=True)
        painter.text('Автоуход включён' if session.workspace_auto else 'Ручная игра · 24 такта',841,158,18,SUBTLE)
        mission=session.mission
        if mission:
            painter.text(f"Смена {mission['turns']} / {mission['total_turns']}",841,200,25,bold=True)
            for x,label,key in ((841,'Здоровье','health'),(1044,'Рост','growth')):
                painter.text(f"{label} {mission[key]:g} %",x,248,17,bold=True)
                painter.box((x,278,190,10),PANEL,4)
                if mission[key]>0:painter.box((x,278,max(1,190*mission[key]/100),10),GREEN if mission['health']>=50 else AMBER,4)
            painter.text('Цель: рост 100 %, здоровье от 50 %',841,309,17,SUBTLE)
            painter.paragraph('Влажность 20–65 %, температура 18–32 °C. Полив или ожидание — один такт. Бак и вентилятор — без хода.',841,348,390,17)
            stress={'dry':'Сухо','wet':'Переувлажнение','cold':'Холодно','hot':'Жарко'}
            message=' / '.join(stress[k] for k in mission['stress']) or ('Урожай готов' if mission['status']=='won' else 'Растения развиваются')
            if mission['status']=='lost':message='Смена завершена без урожая'
            painter.text(message,841,419,17,AMBER if mission['stress'] or mission['status']=='lost' else SUBTLE,width=395)
            painter.text('Вентилятор '+('включён' if session.view.snapshot['fan_on'] else 'выключен')+' · решения принимаешь ты',841,441,15,SUBTLE,width=395)
        else:
            painter.text("Уход за теплицей", 841, 362, 20, bold=True)
            painter.text(session.selected_profile or "Выберите профиль", 841, 393, 18, SUBTLE, width=395)


def draw_window(screen, session, renderer, fonts, now):
    """Составить кадр из камеры, карточек, журнала и открытой панели."""
    area = viewport(screen.get_size())
    screen.fill(INK)
    screen.fill(BACKGROUND, area)
    painter = Painter(screen, area, fonts)
    snapshot = session.view.snapshot
    painter.text("Автономная смена", 25, 6, 34, bold=True)
    painter.text('Практика · отдельный учебный стенд' if session.scene is not None else 'Теплица № 1 · Выращивание урожая',27,47,16,SUBTLE)
    tick = "Ожидание снимка" if snapshot is None else f"Такт {snapshot['tick']:02d}"
    painter.text(tick, 1250, 12, 24, bold=True, align_right=True)
    mode = "Ранний прототип" if session.mode == "starter" else "Защищённая сборка 3.2"
    painter.text(mode, 1250, 46, 16, SUBTLE, align_right=True)
    painter.box((16, 72, 1248, 1), BORDER, 0)

    painter.box((16, 80, 790, 594), PAPER, 15, border=BORDER)
    if session.scene is not None:practice_ui.draw_console(painter,session)
    else:renderer.draw_camera(screen.subsurface(painter.rect(CAMERA_RECT)), session.view, now)
    _cards(painter, snapshot,actual_soil=session.scene is None)
    _trials(painter, session)

    painter.box((16, 688, 1248, 96), PAPER, 13, border=BORDER)
    if not session.journal:
        painter.text("Подтверждения действий появятся здесь", 315, 720, 17, SUBTLE)
    for index, entry in enumerate(list(session.journal)[-2:]):
        y = 705 + index * 35
        painter.text("—" if entry.tick is None else f"{entry.tick:02d}", 316, y, 17, SUBTLE, bold=True)
        painter.text(entry.message, 363, y, 18, width=875)
    for button in buttons(session):
        draw_button(painter, button)
    if session.panel is not None:
        panels.draw(painter, session)
    if session.dialog is not None:
        panels.draw_dialog(painter,session)
    elif session.tutorial_visible:
        panels.draw_tutorial(painter,session)


def _key(session, key, now):
    """Обработать горячие клавиши или редактирование формы и вернуть признак продолжения."""
    if session.dialog is not None:
        if key==pygame.K_ESCAPE: session.dialog=None
        elif key==pygame.K_RETURN: session.confirm_dialog()
        return True
    if session.tutorial_visible:
        if key==pygame.K_ESCAPE:session.finish_tutorial()
        elif key==pygame.K_RETURN:session.tutorial_action()
        return True
    if key==pygame.K_F1:
        session.open_panel('help')
    elif key == pygame.K_ESCAPE:
        if session.panel is None:
            return False
        panels.dismiss(session)
    elif session.panel is not None:
        if session.form is not None and not session.waiting:
            if key == pygame.K_BACKSPACE and session.focus is not None:
                session.form[session.focus] = session.form[session.focus][:-1]
            elif key == pygame.K_TAB:
                fields = ("name", *THRESHOLDS)
                session.focus = fields[(fields.index(session.focus) + 1) % len(fields)]
            elif key == pygame.K_RETURN:
                session.submit_profile()
    elif session.scene is not None and key==pygame.K_RETURN:
        if session.practice_feedback is not None:session.acknowledge()
        else:session.apply_decision()
    elif key == pygame.K_SPACE:
        if session.scene is None and session.mode=='secure':session.manual_action('wait')
        else:session.request(SNAPSHOT_REQUEST)
    elif key == pygame.K_F2:
        session.request(UNKNOWN_OPERATION)
    elif key in (pygame.K_F3, pygame.K_F4):
        if session.scene is None and session.mode=='secure' and key==pygame.K_F3:session.manual_action('wait')
        else:session.care(CYCLE_START if key==pygame.K_F3 else IRRIGATION_REQUEST)
    elif key==pygame.K_v and session.scene is None and session.mode=='secure':
        session.manual_action('fan_off' if session.view.snapshot and session.view.snapshot['fan_on'] else 'fan_on')
    elif key == pygame.K_F5:
        session.open_panel("archive")
    elif key == pygame.K_RIGHT:
        _activate(session, "step", now)
    elif key == pygame.K_r and session.scene is not None:
        session.select_scene(session.scene)
    return True


def _activate(session, action, now):
    """Преобразовать действие кнопки пульта в команду сеанса или открытие панели."""
    if isinstance(action,tuple):session.choose(*action)
    elif action=='apply_decision':session.apply_decision()
    elif action=='acknowledge':session.acknowledge()
    elif action=='manual_wait':session.manual_action('wait')
    elif action=='manual_fan':session.manual_action('fan_off' if session.view.snapshot['fan_on'] else 'fan_on')
    elif action=='stop_auto':session.workspace_auto=False
    elif action in SCENES:
        session.select_scene(action)
    elif action == "step":
        session.next_step_at = None
        session.step()
    elif action == "manual":
        session.step(manual=True)
    elif action == "pause":
        session.toggle_pause(now)
    elif action=='new_shift':
        session.confirm_new_shift()
    elif action=='workspace_auto':
        session.toggle_workspace(now)
    elif action=='retry':
        session.retry_pending()
    elif action=='restore_services':
        session.restore_services()
    elif action in ("reset", "workspace"):
        session.select_scene(session.scene if action == "reset" else None, new_shift=action == "new_shift")
    elif action in ("profiles", "archive", "journal", "result", "summary",'help','mission','practice','automation'):
        session.open_panel(action)
    else:
        session.care(action)


def _click(session, point, now):
    """Найти доступную кнопку под указателем и передать действие пульту или панели."""
    if point is None:
        return
    available = buttons(session) if session.panel is None and session.dialog is None and not session.tutorial_visible else panels.buttons(session)
    for button in available:
        if button.enabled and pygame.Rect(button.rect).collidepoint(point):
            if session.panel is None and session.dialog is None and not session.tutorial_visible:
                _activate(session, button.action, now)
            else:
                panels.click(session, button.action)
            return


def _handle_window_events(session, screen, now):
    """Обработать ввод и вернуть False, если окно пора закрыть."""
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.KEYDOWN and not _key(session, event.key, now):
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            point = logical_position(event.pos, viewport(screen.get_size()))
            _click(session, point, now)
        elif event.type == pygame.TEXTINPUT and session.dialog is None and not session.tutorial_visible and session.form is not None and session.focus and not session.waiting:
            field = session.focus
            limit = 80 if field == "name" else 16
            session.form[field] = (session.form[field] + event.text)[:limit]
        elif event.type == pygame.MOUSEWHEEL and session.dialog is None and not session.tutorial_visible:
            panels.scroll_panel(session, -event.y)
    return True


def run_window(client, mode, scene=None, *, fps=30, data_dir=None):
    """Запустить цикл Pygame в главном потоке процесса."""
    pygame.display.init()
    try:
        pygame.font.init()
        pygame.display.set_mode(WINDOW_SIZE, pygame.RESIZABLE)
        pygame.display.set_caption(f"Автономная смена [{mode}]")
        clock = pygame.time.Clock()
        session = WindowSession(client, mode, scene, data_dir=data_dir)
        renderer = CameraRenderer()
        fonts = {}
        while True:
            screen = pygame.display.get_surface()
            now = monotonic()
            if not _handle_window_events(session, screen, now):
                return 0

            # Ограничиваем чтение очереди, чтобы успевать рисовать и принимать ввод.
            for _ in range(EVENTS_PER_FRAME):
                event = client.receive()
                if event is None:
                    break
                session.receive(event, now)
            session.advance(now)
            draw_window(screen, session, renderer, fonts, now)
            pygame.display.flip()
            clock.tick(fps)
    finally:
        pygame.quit()
