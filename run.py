"""Сценарии на живом Android: обновление с версии из RuStore и основные экраны новой сборки.

python3 run.py old.apk new.apk — old.apk может быть той же сборкой
"""
import re
import sys

from lib import *

old, new = sys.argv[1:3]
DB = f'/data/data/{PKG}/files/trainlog.sqlite'
sh('settings put global window_animation_scale 0; settings put global transition_animation_scale 0')
sh('settings put global hide_error_dialogs 1')
time.sleep(40)  # система после загрузки ещё занята
adb('logcat', '-G', '16M')
adb('logcat', '-c')


def pin(code='2580'):
    for d in code:
        tap(d, exact=True, pause=0.4)
    time.sleep(1.5)


def home():
    """Главный экран приложения, вкладка «Журнал»."""
    for _ in range(6):
        if seen('Журнал | Вкладка') or seen(re.compile(r'^Журнал\b.*Вкладка')):
            tap(re.compile(r'^Журнал\b.*Вкладка'))
            return
        back()
        if seen('Predicted app') or seen('Google app'):
            launch()  # «назад» вывело из приложения
            if seen(re.compile('Введите PIN')):
                pin()
    show()
    raise AssertionError('не вернулись на главный экран')


def section(*names):
    home()
    tap(re.compile(r'^Ещё\b.*Вкладка'))
    for n in names:
        tap_scrolling(n)


@case('1.72: установка и готовая программа')
def _():
    print(adb('install', '-r', old, timeout=300))
    sh(f'pm grant {PKG} android.permission.POST_NOTIFICATIONS')
    launch()
    tap_until(re.compile('^(Дальше|Next)$'), 'Русский')
    tap_until('Русский', 'Дальше')
    tap_until('Дальше', 'Всё тело')
    tap('Всё тело, 3 дня')
    tap('Создать')
    wait('Приседания со штангой', 40)
    back()
    shot('old-today')
    show()


@case('1.72: подход с весом')
def _():
    home()
    tap('Начать', exact=True)
    wait('Завершить тренировку')
    show()
    tap(re.compile(r'^1 \| [—?] кг ×'), index=0)
    wait('Сохранить подход')
    show()
    plus = tap(re.compile(r'^\+(2,5|5|10)$'), pause=0.2)
    for _ in range(11):
        tap_at(plus.x, plus.y, 0.2)
    shot('old-editor')
    tap('Сохранить подход')
    wait('Завершить тренировку')
    show()
    shot('old-session')


@case('1.72: PIN и выход')
def _():
    section('Данные и защита')
    tap_scrolling('Установить PIN')
    pin()
    tap('Готово')
    pin()
    tap('Готово')
    show()
    shot('old-pin')
    log('1.72: запуск', start_time(), 'мс; место', sh(f'du -sk /data/app/*/{PKG}*').split()[:1])
    stop()


@case('обновление поверх 1.72: PIN и тренировка на месте')
def _():
    print(adb('install', '-r', new, timeout=300))
    launch('Введите PIN')
    shot('new-lock')
    pin('2580')
    if seen('Введите PIN') or seen('Неверный PIN'):
        show()
        raise AssertionError('верный PIN не принят')
    wait('Незавершённая тренировка')
    shot('new-today')
    tap('Продолжить')
    wait(re.compile(r'\d кг × '))
    show()
    shot('new-session')
    print(sh(f'pm dump {PKG} | grep -E "versionName|versionCode"'))


@case('вкладки: первое открытие каждой')
def _():
    home()
    for name, expected in (('План', 'Всё тело, 3 дня'), ('Анализ', 'Тоннаж|Сила'), ('Питание', 'Вес'), ('Ещё', 'Данные и защита')):
        tap(re.compile(rf'^{name}\b.*Вкладка'))
        wait(re.compile(expected))
        shot('tab')
    home()
    tap('Продолжить')
    wait('Завершить тренировку')
    show()


def rest_signal(prepare):
    """Пробный сигнал отдыха; prepare — что сделать с телефоном, пока идёт отсчёт. Возвращает, пришёл ли он."""
    tap(re.compile('^Проверить: сигнал'), pause=0.5)
    prepare()
    for _ in range(12):
        time.sleep(4)
        if 'Отдых окончен' in sh('dumpsys notification --noredact'):
            return True
    return False


def awake():
    sh('dumpsys deviceidle unforce; dumpsys battery reset; input keyevent 224; wm dismiss-keyguard')
    time.sleep(3)


@case('сигнал отдыха: экран погашен, режим сна, без точных сигналов')
def _():
    services = sh(f'dumpsys activity services {PKG}')
    assert 'isForeground=true' in services, 'тренировка не держит службу'
    section('Настройки')
    tap_scrolling('Проверить уведомления')
    show()
    shot('notify-check')
    ok = rest_signal(lambda: sh('dumpsys battery unplug; input keyevent 223; dumpsys deviceidle force-idle'))
    print(sh('dumpsys deviceidle get deep'))
    awake()
    assert ok, 'сигнал не пришёл'
    if seen(re.compile('Введите PIN')):
        pin()
    wait(re.compile('подан вовремя'), 20)


@case('сигнал отдыха: приложение убито системой')
def _():
    sh(f'appops set {PKG} SCHEDULE_EXACT_ALARM allow')
    adb('root')
    time.sleep(3)
    adb('wait-for-device')
    ok = rest_signal(lambda: print('killed', sh(f'kill -9 $(pidof {PKG})')))
    awake()
    assert ok, 'сигнал не пришёл'


@case('возврат в тренировку после закрытия')
def _():
    launch('Введите PIN')
    pin()
    home()
    tap('Продолжить')
    wait('Завершить тренировку')
    show()


@case('завершение: подход из уведомления не теряется')
def _():
    # Второму подходу нужен плановый вес, иначе кнопки «По плану» в уведомлении нет: добавляем разминку.
    tap_scrolling('Разминка 40 / 60 / 80%', tries=6)
    if seen('Рабочий вес, кг'):
        type_text('60')
        tap('Сохранить', exact=True)
    show()
    tap('Завершить тренировку')
    tap('Завершить', exact=True)
    wait('Как самочувствие?')
    sh('cmd statusbar expand-notifications')
    time.sleep(2)
    show()
    shot('notification')
    if not seen(re.compile('^По плану( По плану)?$', re.I)):
        # Разворачиваем то, где следующий подход.
        for _ in range(5):
            sh('cmd statusbar expand-notifications')
            time.sleep(3)
            nodes = dump()
            found = match(nodes, re.compile('Expand|Развернуть'))
            ours = match(nodes, re.compile('Разминка · |Подход [0-9]+ из'))
            if found and ours:
                n = min(found, key=lambda n: abs(n.y - ours[0].y))
                tap_at(n.x, n.y)
                break
    tap(re.compile('^По плану( По плану)?$', re.I))
    time.sleep(1.5)
    sh('cmd statusbar collapse')
    time.sleep(1)
    tap('Пропустить', exact=True)
    # Шторка на медленном сервере ещё закрывается и может съесть нажатие.
    if seen('Как самочувствие?'):
        tap('Пропустить', exact=True)
    wait(re.compile('Итог|Готово|Тренировка завершена'), 30)
    show()
    shot('summary')


@case('PIN: закрытие через 11 минут в фоне')
def _():
    print(adb('root'))
    time.sleep(3)
    adb('wait-for-device')
    home()
    sh('input keyevent 3')
    time.sleep(10)  # медленный эмулятор сообщает приложению об уходе в фон не сразу
    sh('settings put global auto_time 0; date @$(( $(date +%s) + 300 ))')
    launch()
    absent('Введите PIN')
    sh('input keyevent 3')
    time.sleep(10)  # медленный эмулятор сообщает приложению об уходе в фон не сразу
    sh('date @$(( $(date +%s) + 660 ))')
    launch('Введите PIN')
    pin('1111')
    wait('Неверный PIN')
    pin()
    wait(re.compile(r'^Журнал\b.*Вкладка'))


@case('копия: отменённая отправка не считается сделанной')
def _():
    section('Данные и защита')
    wait('Копий ещё не было')
    tap('Поделиться копией базы')
    time.sleep(3)
    shot('share-sheet')
    back()
    time.sleep(2)
    if not seen('Данные и защита'):
        back()
    wait('Копий ещё не было')


@case('копия: сохранение, восстановление, отмена')
def _():
    tap('Сохранить копию в файл')
    time.sleep(3)
    show()
    tap(re.compile('^(SAVE|Save|Сохранить|СОХРАНИТЬ)$'))
    wait('Последняя копия', 20)
    tap('Восстановить из копии')
    time.sleep(3)
    show()
    shot('picker')
    tap(re.compile(r'achm-backup.*sqlite'))
    wait('Заменить все данные?')
    tap('Заменить', exact=True)
    time.sleep(4)
    show()
    if seen('Введите PIN'):
        pin()
    wait('Сегодня · ', 40)
    shot('restored')
    section('Данные и защита')
    find_scrolling('Вернуть данные до восстановления')
    shot('undo-tile')
    find_scrolling('PIN установлен')


@case('сломанная база: экран восстановления вместо пустого')
def _():
    stop()
    print(sh(f'ls -la /data/data/{PKG}/files /data/data/{PKG}/files/safety'))
    print(sh(f'cat /data/data/{PKG}/files/errors.log'))
    sh(f'rm -f {DB}-wal {DB}-shm')
    sh(f'dd if=/dev/urandom of={DB} bs=4096 count=20 conv=notrunc')
    launch()
    # Настройки недоступны, поэтому язык — системный.
    wait(re.compile('Введите PIN|Enter PIN'))
    pin()
    wait(re.compile('Не удалось открыть данные|Could not open|t open'))
    show()
    shot('recovery')
    tap(re.compile('Вернуть копию до восстановления|before (the )?(restore|import)', re.I))
    tap(re.compile('^(Вернуть|Restore|Revert|Bring back)$'))
    time.sleep(4)
    if seen('Введите PIN'):
        pin()
    wait('Сегодня · ', 40)
    shot('recovered')



def tab(name):
    home()
    tap(re.compile(rf'^{name}\b.*Вкладка'))


@case('клетчатка: запись на глаз и строка дня')
def _():
    tab('Питание')
    tap_scrolling('Добавить продукт')
    tap('Записать примерно')
    show()
    field(0, '600')
    field(5, '9')
    show()
    shot('quick-food')
    tap('Сохранить', exact=True)
    wait(re.compile('Клетчатка'))
    show()
    shot('fiber-day')


@case('клетчатка: настоящий поиск Open Food Facts')
def _():
    tap_scrolling('Добавить продукт')
    field(0, 'oatmeal')
    back()
    tap_scrolling('Искать в Open Food Facts')
    wait(re.compile(r'ккал · Б|ответил ошибкой|не отвечает|Нет соединения'), 60)
    show()
    shot('off-search')
    back()


@case('замеры тела: запись и история')
def _():
    tab('Анализ')
    tap('Тело')
    tap_scrolling('Записать', exact=True)
    show()
    field(0, '84.5')
    shot('measure-dialog')
    back()
    field(2, '38')
    back()
    show()
    tap('Сохранить', exact=True)
    wait(re.compile('Талия: 84,5 см'))
    show()
    shot('measurements')


@case('чего нет в зале: замены и готовые программы')
def _():
    section('Настройки')
    tap_scrolling('Чего нет в зале')
    tap('Штанга', exact=True)
    tap(re.compile('^Тренажёр'))
    wait('Каких тренажёров нет')
    tap('Машина Смита', exact=True)
    show()
    shot('machines')
    tap('Готово', exact=True)
    wait(re.compile('нет: 1'))
    shot('equipment')
    tap('Готово', exact=True)
    back()
    tab('План')
    tap('Готовые программы')
    find_scrolling('Скрыто без оборудования')
    shot('templates')
    back()


@case('суперсет в программе и в тренировке')
def _():
    # Нужна пятница следующей недели: тренировка этой уже закрыта, а суперсет собираем в пятничном дне.
    ahead = (5 - int(sh('date +%u').strip())) % 7 or 7
    if ahead < 5:
        ahead += 7
    sh(f'date @$(( $(date +%s) + {ahead} * 86400 ))')
    stop()
    launch('Введите PIN')
    pin()
    home()
    tab('План')
    tap('Всё тело, 3 дня')
    wait('Расчётная длительность')
    tap(re.compile('^Пт'))
    tap('Показать меню', index=1)
    tap('Суперсет со следующим')
    wait(re.compile('Суперсет, 2 из 2'))
    shot('plan')
    home()
    tap('Начать', exact=True)
    wait('Завершить тренировку')
    wait(re.compile('Суперсет, 1 из 2'))
    tap(re.compile('^1 \\| [?] кг ×'), index=0)
    plus = tap(re.compile(r'^\+(2,5|5|10)$'), pause=0.3)
    tap('Сохранить подход')
    wait(re.compile(r'\d кг × '))
    assert not seen(re.compile('^Отдых')), 'отдых начался внутри круга'
    show()
    shot('superset-first')
    tap_scrolling(re.compile('^1 \\| [?] кг ×'))
    tap_at(plus.x, plus.y)
    tap('Сохранить подход')
    wait(re.compile('^Отдых'))
    shot('superset-round')


@case('еда одной фразой и питание за период')
def _():
    tab('Питание')
    tap_scrolling('Добавить продукт')
    shot('picker')
    tap('Записать одной фразой')
    # adb печатает только латиницу; «eggs» есть среди синонимов.
    field(0, '3 eggs')
    wait('Яйцо варёное')
    show()
    shot('phrase')
    tap(re.compile('^Записать: '))
    wait('Клетчатка')
    tap('Питание за период')
    wait('Белок')
    show()
    shot('nutrition-stats')
    back()


@case('всплывающее сообщение смахивается вниз')
def _():
    # Сообщение видно четыре секунды: опрос экрана дольше, поэтому снимаем картинками.
    tab('Питание')
    tap_scrolling('Добавить продукт')
    tap('Записать одной фразой')
    field(0, '2 eggs')
    wait('Яйцо варёное')
    tap(re.compile('^Записать: '), pause=0.6)
    shot('toast-before')
    w, h = size()
    sh(f'input swipe {w // 2} {int(h * .85)} {w // 2} {int(h * .93)} 120')
    time.sleep(0.4)
    shot('toast-after')


@case('напоминания о воде попадают в расписание системы')
def _():
    section('Настройки')
    tap_scrolling(re.compile('^Напоминать о воде'))
    wait(re.compile('С 10:00 до 20:00'))
    shot('diet-reminders')
    time.sleep(2)
    n = sh(f'dumpsys alarm | grep -c "{PKG}/com.dexterous"').strip()
    log('сигналов', n)
    assert int(n or 0) >= 20, f'в расписании {n}'
    tap_scrolling(re.compile('^Напоминать о воде'))
    time.sleep(3)
    left = sh(f'dumpsys alarm | grep -c "{PKG}/com.dexterous"').strip()
    log('после выключения', left)
    assert int(left or 0) < int(n), 'напоминания не сняты'


@case('скорость запуска новой сборки')
def _():
    log('новая: запуск', start_time(), 'мс')
    print(sh(f'ls -la /data/data/{PKG}/files /data/data/{PKG}/cache'))


finish()
