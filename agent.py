"""FRC Packs assistant: persistent Chrome, observation, and cautious practice navigation.

Automatically navigates to the practice setup. It deliberately pauses before a match
starts and never buys, opens packs, scraps cards, or spends resources.
"""
import asyncio, json, os, re, sqlite3
from datetime import datetime, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv
from playwright.async_api import async_playwright, Error as PlaywrightError

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
GAME_URL = os.getenv('GAME_URL', 'https://www.frcpacks.com/').strip()
OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
OLLAMA_MODEL = os.getenv('OLLAMA_MODEL', 'llama3.1:8b')
SLOW_MO = int(os.getenv('SLOW_MO', '120'))
PROFILE_DIR = ROOT / 'browser_profile_persistent'
DATA_DIR = ROOT / 'data'
DB_PATH = DATA_DIR / 'agent_memory.sqlite3'


def init_db():
    DATA_DIR.mkdir(exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute('CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, created_at TEXT, url TEXT, title TEXT, page_text TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, created_at TEXT, observation_id INTEGER, model TEXT, category TEXT NOT NULL DEFAULT \'analysis\', note TEXT)')
        cols = {r[1] for r in db.execute('PRAGMA table_info(notes)')}
        for name, decl in [('observation_id','INTEGER'),('model','TEXT'),('category',"TEXT NOT NULL DEFAULT 'analysis'"),('note','TEXT'),('created_at','TEXT')]:
            if name not in cols:
                db.execute(f'ALTER TABLE notes ADD COLUMN {name} {decl}')


def save_observation(url, title, text):
    with sqlite3.connect(DB_PATH) as db:
        cur = db.execute('INSERT INTO observations(created_at,url,title,page_text) VALUES(?,?,?,?)',
            (datetime.now(timezone.utc).isoformat(), url, title, text[:50000]))
        return cur.lastrowid


def ask_ollama(page_text):
    prompt = ('Analyze this FRC Packs game screen. Report only visible facts, likely next steps, '
              'and uncertainty. Do not claim actions were taken. Do not suggest purchases or irreversible actions.\n\n'
              + page_text[:14000])
    try:
        r = requests.post(f'{OLLAMA_URL}/api/chat', json={'model':OLLAMA_MODEL,
            'messages':[{'role':'user','content':prompt}], 'stream':False}, timeout=90)
        r.raise_for_status()
        return r.json().get('message',{}).get('content','(Ollama returned no text.)')
    except Exception as e:
        return f'Ollama analysis unavailable: {e}'


async def snapshot(page):
    return await page.evaluate("""() => ({title:document.title,url:location.href,
      text:document.body?.innerText||'',
      controls:[...document.querySelectorAll('button,a,[role=button],input')].map(e=>({
        tag:e.tagName,role:e.getAttribute('role'),text:(e.innerText||e.getAttribute('aria-label')||e.value||'').trim(),
        disabled:!!e.disabled,href:e.href||''})).filter(x=>x.text).slice(0,160)})""")

async def click_label(page, label):
    """Click one visible, enabled control with an exact accessible/text label."""
    for role in ('button','link'):
        loc = page.get_by_role(role, name=label, exact=True)
        try:
            n = await loc.count()
            for i in range(min(n, 5)):
                item = loc.nth(i)
                if await item.is_visible() and await item.is_enabled():
                    await item.click(timeout=5000)
                    await page.wait_for_timeout(900)
                    print(f'AUTO-NAV: clicked {role} "{label}"')
                    return True
        except PlaywrightError:
            pass
    loc = page.get_by_text(label, exact=True)
    try:
        n = await loc.count()
        for i in range(min(n, 5)):
            item = loc.nth(i)
            if await item.is_visible():
                await item.click(timeout=5000)
                await page.wait_for_timeout(900)
                print(f'AUTO-NAV: clicked text "{label}"')
                return True
    except PlaywrightError:
        pass
    print(f'AUTO-NAV: could not safely find a visible control labelled "{label}"')
    return False

async def show_observation(page):
    d = await snapshot(page)
    txt = d['text']
    oid = save_observation(d['url'], d['title'], txt)
    print('\n'+'='*72+f'\nObservation #{oid} | {d["title"]} | {d["url"]}')
    print('\nPAGE TEXT (first 14000 characters):\n'+txt[:14000])
    print('\nVISIBLE CONTROLS:\n'+json.dumps(d['controls'], indent=2)[:9000])
    note = await asyncio.to_thread(ask_ollama, txt)
    print('\nOLLAMA ANALYSIS:\n'+note)
    with sqlite3.connect(DB_PATH) as db:
        db.execute('INSERT INTO notes(created_at,observation_id,model,category,note) VALUES(?,?,?,?,?)',
          (datetime.now(timezone.utc).isoformat(), oid, OLLAMA_MODEL, 'analysis', note))
    return d

async def navigate_to_practice_setup(page):
    """Best-effort navigation only; never starts the match."""
    d = await snapshot(page)
    text = d['text'].lower()
    if 'battle' not in text or 'bot match' not in text:
        await click_label(page, 'Battle')
        d = await snapshot(page); text = d['text'].lower()
    if 'bot match' in text:
        await click_label(page, 'Bot Match')
        d = await snapshot(page); text = d['text'].lower()
    if 'favorable' in text:
        await click_label(page, 'Favorable')
        d = await snapshot(page); text = d['text'].lower()
    # Stop at setup/selection. A human confirmation is required before starting.
    print('\nPractice setup navigation finished (or reached the safest available stopping point).')
    print('The agent will NOT click Ready, Start, Ranked, purchase, pack-opening, or scrap controls.')
    return d

async def main():
    init_db(); PROFILE_DIR.mkdir(exist_ok=True)
    async with async_playwright() as p:
        print('Launching persistent Google Chrome profile:', PROFILE_DIR)
        context = await p.chromium.launch_persistent_context(user_data_dir=str(PROFILE_DIR),
            channel='chrome', headless=False, slow_mo=SLOW_MO,
            viewport={'width':1440,'height':950}, args=['--disable-background-timer-throttling'])
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            if not page.url or page.url == 'about:blank':
                # Chrome sometimes reports ERR_CONNECTION_RESET on the first navigation.
                # Retry with increasing waits; if it still fails, leave Chrome open so the
                # user can navigate manually rather than crashing the whole agent.
                loaded = False
                for attempt in range(1, 6):
                    try:
                        print(f'Opening FRC Packs (attempt {attempt}/5): {GAME_URL}')
                        await page.goto(GAME_URL, wait_until='commit', timeout=45000)
                        await page.wait_for_load_state('domcontentloaded', timeout=30000)
                        loaded = True
                        break
                    except PlaywrightError as e:
                        print(f'Navigation attempt {attempt} failed: {e}')
                        if attempt < 5:
                            await page.wait_for_timeout(attempt * 2500)
                if not loaded:
                    print('Automatic navigation did not succeed.')
                    print('Chrome will remain open. Navigate to https://www.frcpacks.com/ manually,')
                    print('wait until the page loads, then return here and press Enter.')
                    await asyncio.to_thread(input, 'Press Enter after FRC Packs is visible in Chrome...')
            print('\nLogged-in page loaded (or manual navigation completed). Choose an option:')
            print('1 = Automatically navigate toward Favorable Bot Match setup')
            print('2 = Observe current page only')
            choice = await asyncio.to_thread(input, 'Enter 1 or 2: ')
            if choice.strip() == '1':
                await navigate_to_practice_setup(page)
            await show_observation(page)
            while True:
                cmd = await asyncio.to_thread(input, '\nEnter N to navigate to practice setup again, O to observe, or Q to quit: ')
                cmd = cmd.strip().lower()
                if cmd == 'q': break
                if cmd == 'n': await navigate_to_practice_setup(page)
                if cmd in ('n','o'): await show_observation(page)
        except (KeyboardInterrupt, EOFError):
            print('Stopping agent...')
        finally:
            await context.close()

if __name__ == '__main__':
    try: asyncio.run(main())
    except KeyboardInterrupt: print('Stopped.')
