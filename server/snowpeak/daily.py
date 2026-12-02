"""Once-per-day login reward (Money, see config.py money_daily_login).

The last reward day per account is kept in data/server_state.json ({"<pid>": {"login_reward_day": "YYYY-MM-DD"}}),
outside the game save, because the client never needs it.
"""
import datetime, json, os, time
from . import clock, config
from .account import attr_key

DATA = os.environ.get('SNOWPEAK_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
PATH = os.path.join(DATA, 'server_state.json')

def _load():
    return json.load(open(PATH, encoding='utf-8')) if os.path.exists(PATH) else {}

def _save(d):
    os.makedirs(DATA, exist_ok=True)
    tmp = PATH + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), indent=1)
    os.replace(tmp, PATH)

def login_reward(account, today=None):
    """Grant the daily Money if not yet granted today. Returns the amount granted (0 if none)."""
    amount = int(config.get('money_daily_login'))
    pid = str(account.p.get('Pid'))
    today = today or clock.dt(time.time()).date().isoformat()
    st = _load()
    if amount <= 0 or st.get(pid, {}).get('login_reward_day') == today:
        return 0
    account.set_premium(account.premium() + amount)      # Premium lives in Player.Money (Account.premium)
    dc = int(config.get('gold_daily_login'))          # Gold: attribute group 1, sid 2*2+1
    if dc > 0:
        account.set_attr(1, 5, account.get_attr(1, 5) + dc)
    st.setdefault(pid, {})['login_reward_day'] = today
    _save(st)
    return amount
