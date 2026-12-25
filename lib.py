"""Управление приложением на эмуляторе через adb: ищет элементы по тексту, нажимает, снимает экран."""
import os, re, subprocess, sys, time, traceback  # noqa
import xml.etree.ElementTree as ET

PKG = 'ru.personal.trainlog'
OUT = os.environ.get('OUT', 'device-out')
os.makedirs(OUT, exist_ok=True)
_n = 0
results = []


def adb(*a, timeout=120):
    r = subprocess.run(['adb', *a], capture_output=True, timeout=timeout)
    return r.stdout.decode(errors='replace') + (r.stderr.decode(errors='replace') if r.returncode else '')


def sh(cmd, **k):
    return adb('shell', cmd, **k)


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


class Node:
    def __init__(self, e):
        self.text = ' '.join(x for x in (e.get('text'), e.get('content-desc'), e.get('hint')) if x).replace('\n', ' | ')
        b = [int(x) for x in re.findall(r'-?\d+', e.get('bounds') or '[0,0][0,0]')]
        self.box = b
        self.x, self.y = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
        self.clickable = e.get('clickable') == 'true'
        self.enabled = e.get('enabled') == 'true'
        self.checked = e.get('checked') == 'true'
        self.cls = e.get('class', '').split('.')[-1]

    def __repr__(self):
        return f'{self.text!r} {self.cls} {self.box}{" clickable" if self.clickable else ""}'


def dump():
    for _ in range(6):
        sh('rm -f /sdcard/u.xml')
        sh('uiautomator dump /sdcard/u.xml')
        x = sh('cat /sdcard/u.xml')
        if '<hierarchy' in x:
            try:
                nodes = [Node(e) for e in ET.fromstring(x[x.index('<hierarchy'):]).iter('node')]
                # Сервер медленный: система иногда жалуется на собственный интерфейс.
                if any("isn't responding" in n.text and PKG not in n.text and 'Achm' not in n.text for n in nodes):
                    w = [n for n in nodes if n.text == 'Wait']
                    if w:
                        log('система не отвечает, ждём')
                        sh(f'input tap {w[0].x} {w[0].y}')
                        time.sleep(5)
                        continue
                return nodes
            except ET.ParseError:
                pass
        time.sleep(1)
    return []


def show():
    for n in dump():
        if n.text:
            log('   ', n)


def match(nodes, text, exact=False):
    if isinstance(text, re.Pattern):
        found = [n for n in nodes if text.search(n.text)]
    else:
        found = [n for n in nodes if n.text == text]
        if not found and not exact:
            found = [n for n in nodes if text in n.text]
    found = [n for n in found if n.box[2] > n.box[0] and n.box[3] > n.box[1]]
    # Самый маленький элемент точнее: крупные — это контейнеры с тем же текстом.
    return sorted(found, key=lambda n: (n.box[2] - n.box[0]) * (n.box[3] - n.box[1]))


def wait(text, timeout=30, exact=False):
    end = time.time() + timeout
    while True:
        m = match(dump(), text, exact)
        if m:
            return m
        if time.time() > end:
            shot('missing')
            show()
            raise AssertionError(f'нет на экране: {text if isinstance(text, str) else text.pattern!r}')
        time.sleep(0.7)


def absent(text, exact=False):
    assert not match(dump(), text, exact), f'не должно быть на экране: {text!r}'


def seen(text, exact=False):
    return bool(match(dump(), text, exact))


def tap_at(x, y, pause=1.0):
    sh(f'input tap {x} {y}')
    time.sleep(pause)


def tap(text, index=None, timeout=30, exact=False, pause=1.2):
    m = wait(text, timeout, exact)
    n = m[0] if index is None else sorted(m, key=lambda n: (n.y, n.x))[index]
    log('tap', n)
    tap_at(n.x, n.y, pause)
    return n


def tap_until(text, expected, timeout=120):
    """Нажимает, пока не откроется следующий экран: перегруженный эмулятор теряет касания."""
    for _ in range(4):
        tap(text, timeout=timeout, pause=3)
        if seen(expected):
            return
        timeout = 10
    raise AssertionError(f'нажатие не сработало: {text!r}')


def field(i, text):
    """Вводит текст в i-е поле экрана: подписей у полей в дереве Android нет."""
    f = sorted((n for n in dump() if n.cls == 'EditText'), key=lambda n: (n.y, n.x))
    log('поля', f)
    tap_at(f[i].x, f[i].y)
    for attempt in range(4):
        type_text(text)
        f = sorted((n for n in dump() if n.cls == 'EditText'), key=lambda n: (n.y, n.x))
        # Медленный эмулятор теряет часть нажатий клавиш: проверяем и вводим заново.
        # Поля с PIN скрыты точками, их не проверить.
        if not text or attempt == 3 or any(text in n.text.split() or text == n.text or '•' in n.text for n in f):
            return
        log('ввод дошёл не полностью, повторяем', [n.text for n in f])
        sh('input keyevent 123; input keyevent ' + '67 ' * 20)


def scroll(down=True, frac=0.45):
    w, h = size()
    a, b = int(h * 0.72), int(h * (0.72 - frac))
    if not down:
        a, b = b, a
    sh(f'input swipe {w // 2} {a} {w // 2} {b} 500')
    time.sleep(1.0)


def find_scrolling(text, tries=10, exact=False, down=True):
    w, h = size()
    for _ in range(tries):
        m = [n for n in match(dump(), text, exact) if n.y < h * 0.93]
        if m:
            return m[0]
        scroll(down)
    shot('missing')
    show()
    raise AssertionError(f'не нашлось прокруткой: {text!r}')


def tap_scrolling(text, tries=10, exact=False, down=True):
    n = find_scrolling(text, tries, exact, down)
    log('tap', n)
    tap_at(n.x, n.y, 1.2)


_size = None


def size():
    global _size
    if not _size:
        _size = tuple(int(x) for x in re.findall(r'(\d+)x(\d+)', sh('wm size'))[-1])
    return _size


def shot(name):
    global _n
    _n += 1
    p = f'{OUT}/{_n:02d}-{name}.png'
    with open(p, 'wb') as f:
        f.write(subprocess.run(['adb', 'exec-out', 'screencap', '-p'], capture_output=True).stdout)
    try:
        from PIL import Image
        im = Image.open(p).convert('RGB')
        im.resize((540, im.height * 540 // im.width)).save(p.replace('.png', '.jpg'), quality=80)
        os.remove(p)
    except Exception as e:
        log('shot:', e)


def back(pause=1.0):
    sh('input keyevent 4')
    time.sleep(pause)


def type_text(s):
    sh(f"input text '{s}'")
    time.sleep(0.6)


def launch(wait_for=None):
    sh(f'am start -W -n {PKG}/.MainActivity')
    time.sleep(4)
    if wait_for:
        wait(wait_for, 60)


def start_time():
    """Холодный запуск до первого кадра, мс: среднее из пяти."""
    ms = []
    for _ in range(5):
        stop()
        r = sh(f'am start -W -n {PKG}/.MainActivity')
        t = re.search(r'TotalTime: (\d+)', r)
        if t:  # перегруженный эмулятор иногда не дожидается первого кадра
            ms.append(int(t[1]))
        time.sleep(3)
    log('холодный запуск, мс', ms)
    return sum(ms) // max(len(ms), 1)


def stop():
    sh(f'am force-stop {PKG}')
    time.sleep(1)


def exits():
    """Почему система завершала приложение: сбой, зависание, нехватка памяти или сам сценарий."""
    r = sh(f'dumpsys activity exit-info {PKG}')
    return re.findall(r'timestamp=(\S+ \S+).*?reason=(\d+ \([^)]*\)).*?(?:description=([^\n]*))', r, re.S)[:4]


def crashes():
    return [l for l in adb('logcat', '-d', '-b', 'crash').splitlines() if PKG in l or 'FATAL' in l]


def case(name):
    def deco(f):
        log(f'=== {name}')
        t = time.time()
        try:
            f()
            results.append((name, None))
            log(f'OK  {name} ({time.time() - t:.0f} с)')
        except Exception as e:
            results.append((name, str(e) or type(e).__name__))
            traceback.print_exc()
            shot('FAIL')
            log('последние завершения процесса', exits())
        return f
    return deco


def finish():
    with open(f'{OUT}/exit-info.txt', 'w') as f:
        f.write(sh(f'dumpsys activity exit-info {PKG}'))
    with open(f'{OUT}/logcat.txt', 'w') as f:
        f.write('\n'.join(l for l in adb('logcat', '-d').splitlines() if re.search(r'flutter|trainlog|AndroidRuntime|libc|DEBUG', l))[-300000:])
    c = crashes()
    if c:
        results.append(('без падений', c[0]))
    with open(f'{OUT}/RESULT.txt', 'w') as f:
        for n, e in results:
            f.write(('OK    ' if e is None else 'FAIL  ') + n + ('' if e is None else f': {e}') + '\n')
    print(open(f'{OUT}/RESULT.txt').read())
    sys.exit(1 if any(e for _, e in results) else 0)
