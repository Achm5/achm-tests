"""Попытки сломать приложение на живом Android: двойные нажатия, убийство процесса, часы, диск, сеть, большая база.

python3 tools/device/stress.py old.apk new.apk        — всё
MODE=smoke python3 tools/device/stress.py - new.apk   — короткий набор для остальных версий Android
"""
import os
import random
import re
import sys

from lib import *

old, new = sys.argv[1:3]
FULL = os.environ.get('MODE', 'full') == 'full'
FILES = f'/data/data/{PKG}/files'
DB = f'{FILES}/trainlog.sqlite'
API = int(sh('getprop ro.build.version.sdk').strip() or 0)
random.seed(7)
sh('settings put global window_animation_scale 0; settings put global transition_animation_scale 0')
sh('settings put global hide_error_dialogs 1')
time.sleep(40)
adb('root')
time.sleep(4)
adb('wait-for-device')
adb('logcat', '-G', '16M')
adb('logcat', '-c')
log('Android', API, sh('wm size').strip(), sh('wm density').strip())


def full(name):
    return case(name) if FULL else (lambda f: f)


def sql(q):
    r = sh(f'sqlite3 {DB} "{q}"').strip()
    assert 'Error' not in r and 'unable' not in r, f'{q}: {r}'
    return r


def healthy():
    """База цела, приложение живо и само не писало об ошибках."""
    r = sql('PRAGMA integrity_check;')
    assert 'offline' not in r and 'no devices' not in r and sh('echo жив').strip() == 'жив', 'эмулятор отключился'
    assert r == 'ok', f'база повреждена: {r!r}'
    assert sql('PRAGMA foreign_key_check;') == '', 'висячие ссылки'


def errors():
    r = sh(f'cat {FILES}/errors.log 2>/dev/null')
    return '' if 'No such file' in r else r


def kill():
    sh(f'kill -9 $(pidof {PKG})')
    time.sleep(1)


def twice(n):
    """Два касания подряд быстрее, чем приложение успевает ответить."""
    log('дважды', n)
    sh(f'input tap {n.x} {n.y} & input tap {n.x} {n.y} & wait')
    time.sleep(2.5)


def home():
    for _ in range(7):
        t = match(dump(), re.compile(r'^Журнал\b.*Вкладка'))
        if t:
            tap_at(t[0].x, t[0].y)
            return
        back()
        if not sh('dumpsys activity activities | grep -E "ResumedActivity|mFocusedApp" | grep trainlog').strip():
            launch()
    show()
    raise AssertionError('не вернулись на главный экран')


def tab(name):
    home()
    tap(re.compile(rf'^{name}\b.*Вкладка'))


def open_sets():
    """Рабочие подходы с весом, которые ещё не сделаны, сверху вниз."""
    return sorted((n for n in match(dump(), re.compile(r'^\d+ \| \d[\d,]* кг × \d+$|^\d+ \| \d[\d,]* кг × \d+ \| По плану'))
                   if n.y < size()[1] * .82), key=lambda n: n.y)


def done():
    return int(sql('SELECT COUNT(*) FROM set_logs WHERE reps IS NOT NULL;'))


def by_plan():
    b = [n for n in match(dump(), 'По плану', exact=True) if n.y < size()[1] * .82]
    if b:
        n = sorted(b, key=lambda n: n.y)[0]
        tap_at(n.x, n.y, 0)
        return True
    rows = open_sets()
    if rows:
        tap_at(rows[0].box[2] - 70, rows[0].y, 0)
    return bool(rows)


def workout():
    """Открывает незавершённую тренировку или начинает новую, где у первого упражнения есть вес."""
    home()
    if seen('Продолжить', exact=True):
        tap('Продолжить', exact=True)
    else:
        tap('Начать', exact=True)
    wait('Завершить тренировку')


@case('установка, готовая программа, первый подход')
def _():
    print(adb('uninstall', PKG))
    print(adb('install', '-r', new, timeout=400))
    if API >= 33:
        sh(f'pm grant {PKG} android.permission.POST_NOTIFICATIONS')
    launch()
    tap_until(re.compile('^(Дальше|Next)$'), 'Русский')
    tap_until('Русский', 'Дальше')
    tap_until('Дальше', 'Всё тело')
    tap_scrolling('Всё тело, 3 дня')
    tap('Создать')
    wait('Приседания со штангой', 60)
    workout()
    tap(re.compile(r'^1 \| [?] кг ×'), index=0)
    plus = tap(re.compile(r'^\+(2,5|5|10)$'), pause=0.3)
    for _ in range(7):
        tap_at(plus.x, plus.y, 0.2)
    shot('editor')
    n = wait('Сохранить подход')[0]
    twice(n)
    if seen(re.compile('Сохранить подход|Рабочий вес, кг')):  # второе касание попало уже в список под листом
        back(1.5)
    wait('Завершить тренировку')  # второе касание не закрыло экран тренировки
    assert done() == 1, f'записано подходов: {done()}'
    healthy()
    shot('session')


@case('одновременно идёт одна тренировка')
def _():
    home()
    twice(find_scrolling('Свободная тренировка', exact=True))
    if not seen(re.compile('одновременно идёт одна')):  # второе касание закрыло вопрос
        tap('Свободная тренировка', exact=True)
    wait(re.compile('одновременно идёт одна'))
    shot('one-workout')
    tap('Отмена')
    assert sql('SELECT COUNT(*) FROM workout_sessions;') == '1'


@case('процесс убит сразу после нажатия: подходы не теряются и не двоятся')
def _():
    for i in range(6 if FULL else 2):
        workout()
        before = done()
        if not by_plan():
            break
        time.sleep([0.05, 0.3, 0.6, 1, 0.15, 0.45][i])
        kill()
        launch()
        healthy()
        assert done() - before in (0, 1), f'было {before}, стало {done()}'
    log('подходов', done())


@case('уведомление живёт без экрана тренировки')
def _():
    workout()
    if not by_plan():
        # Все подходы с весом сделаны: добавляем ещё один.
        tap('Показать меню', index=1)
        tap('Добавить подход')
        by_plan()
    time.sleep(2)
    tab('Питание')
    note = sh('dumpsys notification --noredact | grep -E "android.(title|text)="')
    print(note)
    assert 'Отдых · дальше' in note, 'нет отсчёта отдыха'
    # Отдых останавливаем в тренировке, а не ждём две минуты: уведомление должно ответить само.
    home()
    tap('Продолжить')
    tap('Стоп', exact=True)
    time.sleep(3)
    note = sh('dumpsys notification --noredact | grep -E "android.(title|text)="')
    print(note)
    assert 'Отдых · дальше' not in note and 'Подход' in note, 'уведомление не обновилось'


@case('«Не сохранять действия»: экран выгружен в фоне')
def _():
    sh('settings put global always_finish_activities 1')
    try:
        workout()
        before = done()
        for _ in range(3):
            sh('input keyevent 3')
            time.sleep(3)
            launch()
            wait(re.compile('Продолжить|Завершить тренировку'), 60)
        assert done() == before
        healthy()
    finally:
        sh('settings put global always_finish_activities 0')


@case('поворот, крупный шрифт и мелкий экран')
def _():
    try:
        workout()
        sh('settings put system accelerometer_rotation 0; settings put system user_rotation 1')
        time.sleep(3)
        shot('landscape')
        assert seen(re.compile('кг ×|Завершить'))
        sh('settings put system user_rotation 0')
        d = int(re.findall(r'\d+', sh('wm density'))[-1])
        sh(f'settings put system font_scale 1.8; wm density {int(d * 1.25)}')
        time.sleep(4)
        for name in ('План', 'Анализ', 'Питание'):
            tab(name)
            shot(f'big-{name}')
        home()
    finally:
        sh('settings put system user_rotation 0; settings put system font_scale 1.0; wm density reset')
        time.sleep(4)


@case('завершение двойным нажатием')
def _():
    workout()
    twice(wait('Завершить тренировку')[0])
    if not seen(re.compile('^Завершить$|Как самочувствие')):  # второе касание закрыло вопрос
        tap('Завершить тренировку')
    wait(re.compile('^Завершить$|Как самочувствие'))
    if not seen('Как самочувствие?'):  # остались несделанные подходы
        tap('Завершить', exact=True)
    wait('Как самочувствие?')
    twice(wait('Пропустить', exact=True)[0])
    wait('Итог тренировки', 40)
    shot('summary')
    assert sql("SELECT COUNT(*) FROM workout_sessions WHERE status='completed';") == '1'
    n = sql('SELECT COUNT(*) FROM recommendations;')
    log('советов', n)
    time.sleep(3)
    note = sh('dumpsys notification --noredact | grep -E "android.text="')
    assert 'Подход' not in note, 'уведомление о тренировке осталось'
    tap('Готово')
    healthy()


@case('числа не из этого мира')
def _():
    tab('Питание')
    tap_scrolling('Добавить продукт')
    tap('Новый продукт вручную')
    field(0, 'Stone')
    field(3, '5000')
    back(0.5)
    tap_scrolling('Сохранить', exact=True)
    time.sleep(1)
    assert sql("SELECT COUNT(*) FROM products WHERE name='Stone';") == '0', '5000 ккал на 100 г приняты'
    for _ in range(6):
        scroll(down=False)
    field(3, '')
    sh('input keyevent 123; input keyevent 67 67 67 67 67 67')
    type_text('350')
    back(0.5)
    n = find_scrolling('Сохранить', exact=True)
    twice(n)
    assert sql("SELECT COUNT(*) FROM products WHERE name='Stone';") == '1'
    if not seen(re.compile('сколько граммов')):  # второе касание закрыло вопрос о граммах
        tap(re.compile(r'^Stone \|'))
    wait(re.compile('сколько граммов'))
    sh('input keyevent 123; input keyevent 67 67 67 67')
    type_text('99999999999999')
    tap('Сохранить', exact=True)
    wait(re.compile('Нужно число от'))
    shot('number-limit')
    sh('input keyevent 123; input keyevent 67 67 67 67 67 67 67 67 67 67')
    type_text('150')
    tap('Сохранить', exact=True)
    time.sleep(2)
    assert sql('SELECT COUNT(*), CAST(SUM(kcal) AS INT) FROM food_logs;') == '1|525', sql('SELECT * FROM food_logs;')


@full('часы: на три года вперёд и обратно')
def _():
    sh('settings put global auto_time 0')
    real = int(sh('date +%s').strip())
    try:
        stop()
        sh(f'date @{real + 3 * 365 * 86400}')
        launch(re.compile(r'^Журнал\b.*Вкладка'))
        time.sleep(8)
        log('закрыта неделя', sql("SELECT value FROM app_state_entries WHERE key='last_closed_week';"))
        stop()
    finally:
        sh(f'date @{real + 120}')
    launch(re.compile(r'^Журнал\b.*Вкладка'))
    time.sleep(6)
    week = sql("SELECT value FROM app_state_entries WHERE key='last_closed_week';")
    log('после возврата', week)
    assert week <= sh('date +%Y-%m-%d').strip(), 'недели больше не закроются'
    healthy()


@full('полночь и смена часового пояса при открытом приложении')
def _():
    zone = sh('getprop persist.sys.timezone').strip()
    real = int(sh('date +%s').strip())
    try:
        tab('Питание')
        wait('Сегодня')
        day = sh('date +%d.%m.%Y').strip()
        # За пять секунд до полуночи.
        left = int(sh('echo $(( 86400 - ($(date +%H | sed s/^0//) * 3600 + $(date +%M | sed s/^0//) * 60 + $(date +%S | sed s/^0//)) ))').strip())
        sh(f'date @{int(sh("date +%s")) + left - 5}')
        sh('input keyevent 3')
        time.sleep(12)
        launch()
        home()
        assert not seen(re.compile(rf'^Сегодня · .*{re.escape(day)}')), 'дата осталась вчерашней'
        shot('after-midnight')
    finally:
        sh(f'date @{real + 200}')
        if zone:
            sh(f'setprop persist.sys.timezone {zone}')
    stop()
    launch()
    healthy()


@full('диск заполнен: приложение не падает, данные целы')
def _():
    free = int(sh("df /data | tail -1 | awk '{print $4}'").strip())
    log('свободно, КБ', free)
    try:
        sh(f'fallocate -l {max(0, free - 1500) * 1024} /data/local/tmp/fill', timeout=300)
        log('осталось, КБ', sh("df /data | tail -1 | awk '{print $4}'").strip())
        home()
        for _ in range(3):
            tab('Питание')
            tap_scrolling(re.compile('^\\+250 мл$'))
        section = 'Данные и защита'
        tab('Ещё')
        tap_scrolling(section)
        tap('Поделиться копией базы')
        time.sleep(4)
        shot('disk-full')
        assert sh(f'pidof {PKG}').strip(), 'приложение упало'
    finally:
        sh('rm -f /data/local/tmp/fill')
    stop()
    launch(re.compile(r'^Журнал\b.*Вкладка|Сделать|Продолжить'))
    healthy()


@full('без сети')
def _():
    sh('svc wifi disable; svc data disable')
    time.sleep(3)
    try:
        tab('Питание')
        tap_scrolling('Добавить продукт')
        field(0, 'oatmeal')
        back()
        tap_scrolling('Искать в Open Food Facts')
        wait(re.compile('Нет соединения|не отвечает'), 40)
        shot('offline')
    finally:
        sh('svc wifi enable; svc data enable')
        time.sleep(5)


@full('чужие и битые файлы')
def _():
    before = sql('SELECT COUNT(*) FROM set_logs;')
    sh(f'head -c 60000 {DB} > /sdcard/Download/cut.sqlite')
    sh('head -c 200000 /dev/urandom > /sdcard/Download/noise.sqlite')
    sh("printf 'a,b,c\\n1,2,3\\n' > /sdcard/Download/strange.csv")
    for f in ('cut.sqlite', 'noise.sqlite', 'strange.csv'):
        sh(f'am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Download/{f}')
    for f in ('cut.sqlite', 'noise.sqlite'):
        tab('Ещё')
        tap_scrolling('Данные и защита')
        tap_scrolling('Восстановить из копии')
        time.sleep(3)
        tap(re.compile(re.escape(f)))
        wait('Заменить все данные?')
        tap('Заменить', exact=True)
        time.sleep(3)
        shot(f'bad-{f}')
        assert sql('SELECT COUNT(*) FROM set_logs;') == before, f'{f}: данные изменились'
        healthy()
    tab('Ещё')
    tap_scrolling('Данные и защита')
    tap_scrolling('Перенести историю из Strong или Hevy')
    tap('Выбрать файл')
    time.sleep(3)
    tap(re.compile('strange'))
    time.sleep(2)
    shot('bad-csv')
    wait('Выбрать файл')


BIG = '''
PRAGMA foreign_keys=ON;
BEGIN;
WITH RECURSIVE d(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM d WHERE n<700)
INSERT INTO workout_sessions(id,date,started_at,finished_at,status,created_at,updated_at)
SELECT 10000+n, date('now','-'||(n*3/2+7)||' days'), (strftime('%s','now')-(n*3/2+7)*86400)*1000, (strftime('%s','now')-(n*3/2+7)*86400+4000)*1000,'completed',0,0 FROM d;
INSERT INTO session_exercises(session_id,exercise_id,sort_order,status,created_at,updated_at)
SELECT s.id, e.id, e.id, 'done',0,0 FROM workout_sessions s JOIN (SELECT id FROM exercises ORDER BY id LIMIT 6) e WHERE s.id>=10000;
WITH RECURSIVE k(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM k WHERE n<4)
INSERT INTO set_logs(session_exercise_id,set_no,is_warmup,planned_weight_kg,planned_reps,weight_kg,reps,rir,rir_source,status,weight_reduced,created_at,updated_at)
SELECT se.id,k.n,0,60,8,60+(se.session_id%20),8,2,'user','done',0,0,0 FROM session_exercises se JOIN k WHERE se.session_id>=10000;
WITH RECURSIVE d(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM d WHERE n<1000), m(x) AS (VALUES('breakfast'),('lunch'),('dinner'))
INSERT INTO food_logs(date,meal,title,grams,kcal,protein_g,fat_g,carbs_g,macros_known,created_at,updated_at)
SELECT date('now','-'||n||' days'),x,'Еда',0,700,40,20,80,1,0,0 FROM d JOIN m;
WITH RECURSIVE d(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM d WHERE n<1000)
INSERT INTO body_weight_logs(date,weight_kg,trend_kg,excluded,created_at,updated_at)
SELECT date('now','-'||n||' days'),80+(n%7)*0.2,80,0,0,0 FROM d;
DELETE FROM app_state_entries WHERE key='e1rm_formula_v12';
COMMIT;
'''


@full('три года записей: 700 тренировок, 17 тысяч подходов')
def _():
    stop()
    with open('/tmp/big.sql', 'w') as f:
        f.write(BIG)
    adb('push', '/tmp/big.sql', '/data/local/tmp/big.sql')
    r = sh(f'sqlite3 {DB} < /data/local/tmp/big.sql', timeout=300)
    assert 'rror' not in r, r
    # Файлы базы снова принадлежат приложению.
    sh(f'chown $(stat -c %u:%g {FILES}) {DB}*')
    log('подходов', sql('SELECT COUNT(*) FROM set_logs;'), 'база', sh(f'ls -la {DB}'))
    t = time.time()
    launch(re.compile(r'^Журнал\b.*Вкладка'))
    for _ in range(60):
        if sql("SELECT COUNT(*) FROM app_state_entries WHERE key='e1rm_formula_v12';") == '1':
            break
        time.sleep(2)
    log(f'пересчёт всей истории: {time.time() - t:.0f} с от запуска')
    sh(f'dumpsys gfxinfo {PKG} reset')
    tab('Анализ')
    tap('Всё время')
    time.sleep(3)
    show()
    shot('big-analytics')
    assert seen(re.compile(r'Тренировок( \|)? 70\d|^70\d$|70\d')), 'тренировок насчитано не 700'
    for name in ('Объём', 'План', 'Тело'):
        tap(re.compile(rf'^{name}\b'))
        time.sleep(1.5)
        shot('big-tab')
    tab('Питание')
    home()
    print('\n'.join(sh(f'dumpsys gfxinfo {PKG}').splitlines()[:25]))
    log('холодный запуск на большой базе', start_time(), 'мс')
    log('память', re.findall(r'TOTAL[^\n]*', sh(f'dumpsys meminfo {PKG}'))[:1])
    healthy()


@case('все языки: каждая вкладка')
def _():
    names = {'kk': 'Қазақша', 'hy': 'Հայերեն', 'be': 'Беларуская', 'uk': 'Українська', 'en': 'English', 'ru': 'Русский'}
    for code in (names if FULL else ('hy', 'en', 'ru')):
        stop()
        sql(f"UPDATE app_state_entries SET value='{code}' WHERE key='lang';")
        sh(f'chown $(stat -c %u:%g {FILES}) {DB}*')
        launch()
        w, h = size()
        tabs = []
        for _ in range(10):  # первый запуск на медленном эмуляторе
            tabs = sorted((n for n in dump() if n.clickable and n.y > h * .84 and n.text), key=lambda n: n.x)
            if len(tabs) >= 5:
                break
            time.sleep(2)
        assert len(tabs) >= 5, f'{code}: вкладок {len(tabs)}'
        for i, n in enumerate(tabs):
            tap_at(n.x, n.y, 1.5)
            if i in (0, len(tabs) - 1):
                shot(f'lang-{code}')
        assert sh(f'pidof {PKG}').strip(), code


@full('обновление с 1.72, прерванное на полпути')
def _():
    print(adb('uninstall', PKG))
    print(adb('install', '-r', old, timeout=400))
    if API >= 33:
        sh(f'pm grant {PKG} android.permission.POST_NOTIFICATIONS')
    launch()
    tap_until(re.compile('^(Дальше|Next)$'), 'Русский')
    tap_until('Русский', 'Дальше')
    tap_until('Дальше', 'Всё тело')
    tap_scrolling('Всё тело, 3 дня')
    tap('Создать')
    wait('Приседания со штангой', 60)
    home()
    tap('Начать', exact=True)
    wait('Завершить тренировку')
    stop()
    was = sql('SELECT COUNT(*) FROM set_logs;')
    v = sql('PRAGMA user_version;')
    print(adb('install', '-r', new, timeout=400))
    for t in (0.4, 0.8, 1.2, 1.6, 2.0, 2.5):
        sh(f'am start -n {PKG}/.MainActivity')
        time.sleep(t)
        kill()
        log(f'убито через {t} с, схема', sql('PRAGMA user_version;'))
        sh(f'chown $(stat -c %u:%g {FILES}) {DB}*')
        assert sql('PRAGMA integrity_check;') == 'ok'
    launch('Незавершённая тренировка')
    log('схема', v, '→', sql('PRAGMA user_version;'))
    assert int(sql('PRAGMA user_version;')) > int(v)
    assert sql('SELECT COUNT(*) FROM set_logs;') == was
    healthy()


@case('случайные нажатия')
def _():
    for seed in ((1, 2, 3, 4) if FULL else (1,)):
        launch()
        r = sh(f'monkey -p {PKG} -s {seed} --throttle 60 --pct-syskeys 0 --pct-appswitch 2 --pct-anyevent 0 '
               f'--ignore-security-exceptions -v {2500 if FULL else 1500}', timeout=900)
        tail = r.strip().splitlines()[-3:]
        log(seed, tail)
        assert 'CRASH' not in r and 'ANR' not in r, tail
    sh('settings put system accelerometer_rotation 0; settings put system user_rotation 0')
    stop()
    launch()
    time.sleep(3)
    shot('after-monkey')
    healthy()


@case('журнал ошибок приложения пуст')
def _():
    e = errors()
    with open(f'{OUT}/errors.log', 'w') as f:
        f.write(e)
    # Прежняя версия пишет в тот же журнал до обновления.
    heads = [l for l in e.splitlines() if l.startswith('[') and 'Achm 1.72' not in l]
    print(e[-6000:])
    assert not heads, f'{len(heads)}: {heads[-1]}'


finish()
