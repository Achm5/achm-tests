"""Кнопка «По плану» в уведомлении при включённом PIN, много раз подряд.

python3 notify.py new.apk
Ищем редкий сбой: после нажатия вместо тренировки показан ввод PIN, то есть процесс приложения перезапустился.
"""
import os
import re
import sys

from lib import *

new = sys.argv[1]
ROUNDS = int(os.environ.get('ROUNDS', '10'))
FILES = f'/data/data/{PKG}/files'
SAVED = '/data/local/tmp/saved'
sh('settings put global window_animation_scale 0; settings put global transition_animation_scale 0')
sh('settings put global hide_error_dialogs 1')
time.sleep(40)
adb('root')
time.sleep(4)
adb('wait-for-device')
adb('logcat', '-G', '16M')
adb('logcat', '-c')
PLAN = re.compile('^По плану( По плану)?$', re.I)


def pin(code='2580'):
    for d in code:
        tap(d, exact=True, pause=0.4)
    time.sleep(1.5)


def pid():
    return sh(f'pidof {PKG}').strip()


def done():
    return int(sh(f'sqlite3 {FILES}/trainlog.sqlite "SELECT COUNT(*) FROM set_logs WHERE reps IS NOT NULL;"').strip())


def home():
    for _ in range(7):
        t = match(dump(), re.compile(r'^Журнал\b.*Вкладка'))
        if t:
            tap_at(t[0].x, t[0].y)
            return
        back()
    raise AssertionError('не вернулись на главный экран')


@case('подготовка: программа, разминка с весом, PIN')
def _():
    print(adb('uninstall', PKG))
    print(adb('install', '-r', new, timeout=400))
    sh(f'pm grant {PKG} android.permission.POST_NOTIFICATIONS')
    launch()
    tap_until(re.compile('^(Дальше|Next)$'), 'Русский')
    tap_until('Русский', 'Дальше')
    tap_until('Дальше', 'Всё тело')
    tap_scrolling('Всё тело, 3 дня')
    tap('Создать')
    wait('Приседания со штангой', 60)
    home()
    tap(re.compile(r'^Ещё\b.*Вкладка'))
    tap_scrolling('Данные и защита')
    tap_scrolling('Установить PIN')
    pin()
    tap('Готово')
    pin()
    tap('Готово')
    home()
    tap('Начать', exact=True)
    wait('Завершить тренировку')
    tap_scrolling('Разминка 40 / 60 / 80%', tries=6)
    if seen('Рабочий вес, кг'):
        type_text('60')
        tap('Сохранить', exact=True)
    show()
    shot('ready')
    stop()
    print(sh(f'rm -rf {SAVED}; cp -a {FILES} {SAVED}; ls -la {SAVED}'))


def round_(n):
    stop()
    # Содержимое меняем внутри папки: владелец и метки SELinux остаются прежними.
    sh(f'rm -f {FILES}/trainlog.sqlite*; cp -a {SAVED}/trainlog.sqlite* {FILES}/')
    launch('Введите PIN')
    pin()
    home()
    tap('Продолжить')
    wait('Завершить тренировку')
    if n % 3 == 2:  # приложение побывало в фоне, но меньше 10 минут
        sh('input keyevent 3')
        time.sleep(60)
        launch('Завершить тренировку')
    tap('Завершить тренировку')
    tap('Завершить', exact=True)
    wait('Как самочувствие?')
    before, sets = pid(), done()
    for _ in range(6):
        sh('cmd statusbar expand-notifications')
        time.sleep(3)
        nodes = dump()
        if match(nodes, PLAN):
            break
        found = match(nodes, re.compile('Expand|Развернуть'))
        ours = match(nodes, re.compile('Разминка · |Подход [0-9]+ из'))
        if found and ours:
            x = min(found, key=lambda e: abs(e.y - ours[0].y))
            tap_at(x.x, x.y)
    tap(PLAN)
    time.sleep(1.5)
    sh('cmd statusbar collapse')
    time.sleep(1)
    after = pid()
    log(f'повтор {n}: процесс {before} -> {after}, подходов {sets} -> {done()}')
    if before != after or seen('Введите PIN'):
        shot('restart')
        log('завершения процесса', exits())
        with open(f'{OUT}/restart-{n}.txt', 'w') as f:
            f.write(adb('logcat', '-d')[-3000000:])
        raise AssertionError(f'приложение перезапустилось: {before} -> {after}')
    assert done() == sets + 1, f'подход из уведомления не записан: {sets} -> {done()}'
    tap('Пропустить', exact=True)
    if seen('Как самочувствие?'):
        tap('Пропустить', exact=True)
    wait(re.compile('Итог|Готово|Тренировка завершена'), 30)


for i in range(1, ROUNDS + 1):
    case(f'«По плану» при включённом PIN, повтор {i}')(lambda i=i: round_(i))

finish()
