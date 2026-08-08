from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx
from websockets.sync.client import connect

from core.models import BookingContactProfile
from ingestion.mcp_config import DEBUG_PORT


@dataclass
class FormFillResult:
    populated: dict[str, bool]
    missing: list[str]
    cheapest_course: dict | None


class LocalChromePage:
    """Minimal local CDP client. Expressions and results are never logged."""

    def __init__(self, port: int = DEBUG_PORT):
        targets = httpx.get(f"http://127.0.0.1:{port}/json", timeout=2).json()
        pages = [target for target in targets if target.get("type") == "page"]
        if not pages:
            raise RuntimeError("Debug Chrome has no open page target.")
        self.websocket_url = pages[0]["webSocketDebuggerUrl"]
        self._next_id = 1

    def evaluate(self, expression: str) -> dict:
        return self.command(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
            },
        ).get("result", {}).get("value", {})

    def command(self, method: str, params: dict) -> dict:
        with connect(self.websocket_url, open_timeout=5) as socket:
            request_id = self._next_id
            self._next_id += 1
            socket.send(
                json.dumps(
                    {
                        "id": request_id,
                        "method": method,
                        "params": params,
                    }
                )
            )
            while True:
                response = json.loads(socket.recv())
                if response.get("id") != request_id:
                    continue
                if "error" in response:
                    raise RuntimeError("Local Chrome form operation failed.")
                result = response.get("result", {})
                if result.get("result", {}).get("subtype") == "error":
                    raise RuntimeError("Local Chrome rejected the form operation.")
                return result

    def insert_text(self, selector: str, value: str) -> None:
        safe_selector = json.dumps(selector)
        focused = self.evaluate(
            f"(() => {{ const el=document.querySelector({safe_selector}); "
            "if (!el) return false; el.focus(); el.select(); return true; })()"
        )
        if not focused:
            raise RuntimeError("Reservation contact field was not found.")
        self.command("Input.insertText", {"text": value})
        self.command(
            "Input.dispatchKeyEvent",
            {"type": "rawKeyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9},
        )
        self.command(
            "Input.dispatchKeyEvent",
            {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9},
        )

    def navigate(self, url: str) -> None:
        safe_url = json.dumps(url)
        self.evaluate(f"window.location.assign({safe_url}); true")
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                if self.evaluate("document.readyState") == "complete":
                    return
            except (RuntimeError, OSError):
                pass
            time.sleep(0.25)
        raise RuntimeError("Reservation detail page did not finish loading.")


def _fill_script(profile: BookingContactProfile) -> str:
    # This string goes directly to localhost Chrome over CDP. Callers must not
    # print/log it because it contains the private contact profile.
    contact = json.dumps(profile.model_dump(), ensure_ascii=False)
    return rf"""
(() => {{
  const contact = {contact};
  const hiragana = (value) => Array.from(value).map((char) => {{
    const code = char.charCodeAt(0);
    return code >= 0x30A1 && code <= 0x30F6
      ? String.fromCharCode(code - 0x60) : char;
  }}).join('');
  contact.first_name_kana = hiragana(contact.first_name_kana);
  contact.last_name_kana = hiragana(contact.last_name_kana);
  contact.full_name = `${{contact.last_name}} ${{contact.first_name}}`.trim();
  const selectedPhone = location.hostname === 'yoyaku.tabelog.com' && contact.japanese_phone
    ? contact.japanese_phone : contact.phone;
  const phoneDigits = selectedPhone.replace(/\D/g, '');
  const phoneField = Array.from(document.querySelectorAll('input')).find((el) =>
    /telephone|phone|tel/i.test([el.name, el.id, el.placeholder,
      el.getAttribute('aria-label')].filter(Boolean).join(' ')));
  const isTabelog = location.hostname === 'yoyaku.tabelog.com';
  const isHotPepper = location.hostname === 'www.hotpepper.jp';
  const isTableCheck = location.hostname === 'www.tablecheck.com';
  const requiresSplitName = isTabelog || isHotPepper;
  const requiresKana = isTabelog || isHotPepper;
  if (isTabelog && phoneDigits.length === 11) {{
    contact.phone = `${{phoneDigits.slice(0, 3)}}-${{phoneDigits.slice(3, 7)}}-${{phoneDigits.slice(7)}}`;
  }} else if (isTabelog && phoneDigits.length === 10) {{
    contact.phone = `${{phoneDigits.slice(0, 2)}}-${{phoneDigits.slice(2, 6)}}-${{phoneDigits.slice(6)}}`;
  }} else {{
    const allowsPlus = Boolean(phoneField && /\+/.test(phoneField.placeholder || ''));
    contact.phone = allowsPlus && selectedPhone.trim().startsWith('+')
      ? `+${{phoneDigits}}` : phoneDigits;
  }}
  const controls = Array.from(document.querySelectorAll('input, textarea'));
  const descriptor = (el) => [el.name, el.id, el.placeholder,
    el.getAttribute('aria-label')].filter(Boolean).join(' ').toLowerCase();
  const setValue = (el, value) => {{
    el.focus();
    if (typeof el.select === 'function') el.select();
    // Tabelog's Catalyst form controller only observes browser-like editing.
    // execCommand emits the same input path as interactive text insertion;
    // retain the native-setter fallback for simpler provider forms.
    const inserted = document.execCommand('insertText', false, value);
    if (inserted) {{
      el.dispatchEvent(new Event('change', {{bubbles: true}}));
      el.blur();
      return;
    }}
    const proto = el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    setter.call(el, value);
    el.dispatchEvent(new Event('input', {{bubbles: true}}));
    el.dispatchEvent(new Event('change', {{bubbles: true}}));
    el.blur();
  }};
  const find = (patterns, excludes = []) => controls.find((el) => {{
    const text = descriptor(el);
    return patterns.some((pattern) => text.includes(pattern)) &&
      !excludes.some((pattern) => text.includes(pattern));
  }});
  const specs = [
    ['last_name_kana', ['sei_kana', 'last_name_kana', 'family_name_kana',
      'kana_name1', 'familynamekana'], [], requiresKana],
    ['first_name_kana', ['mei_kana', 'first_name_kana', 'given_name_kana',
      'kana_name2', 'firstnamekana'], [], requiresKana],
    ['last_name', ['sei', 'last_name', 'family_name', 'person_name1',
      'familyname'], ['kana'], requiresSplitName],
    ['first_name', ['mei', 'first_name', 'given_name', 'person_name2',
      'firstname'], ['kana'], requiresSplitName],
    ['full_name', ['full_name', 'fullname', 'customer_name', 'guest_name',
      'reservation_name', 'your-name'], ['kana'], false],
    ['phone', ['telephone', 'phone', 'tel'], [], true],
    ['email', ['email', 'mail'], [], true],
    ['last_name_latin', ['last_name_latin', 'family_name_latin', 'last_roman'], [], false],
    ['first_name_latin', ['first_name_latin', 'given_name_latin', 'first_roman'], [], false],
    ['postal_code', ['postal', 'zip'], [], false],
    ['prefecture', ['prefecture', 'state', 'province'], [], false],
    ['city', ['city', 'locality'], [], false],
    ['address_line', ['address_line', 'street_address', 'address1'], [], false]
  ];
  const populated = {{}};
  for (const [key, patterns, excludes] of specs) {{
    const el = find(patterns, excludes);
    populated[key] = Boolean(el);
    if (el) setValue(el, contact[key]);
  }}

  // Hot Pepper checks this marketing opt-in by default. It is unrelated to
  // completing a reservation, so staging should leave the user unsubscribed.
  if (isHotPepper) {{
    const marketing = document.querySelector('#mailMagazineFlg');
    if (marketing && marketing.checked) {{
      marketing.click();
    }}
  }}
  if (isTableCheck) {{
    for (const selector of ['#create_account', '#reservation_customer_allow_marketing']) {{
      const optional = document.querySelector(selector);
      if (optional && optional.checked) optional.click();
    }}
  }}

  const priceOf = (text) => {{
    const normalized = text.replace(/,/g, '');
    const match = normalized.match(/(?:¥|￥)?\s*(\d{{3,6}})\s*(?:円|yen)?/i);
    return match ? Number(match[1]) : null;
  }};
  let cheapestCourse = null;
  for (const select of document.querySelectorAll('select')) {{
    const choices = Array.from(select.options)
      .map((option) => ({{option, price: priceOf(option.textContent || '')}}))
      .filter((item) => item.price && item.price > 0)
      .sort((a, b) => a.price - b.price);
    if (!choices.length) continue;
    const choice = choices[0];
    select.value = choice.option.value;
    select.dispatchEvent(new Event('change', {{bubbles: true}}));
    cheapestCourse = {{name: choice.option.textContent.trim(), price_per_person: choice.price}};
    break;
  }}
  if (!cheapestCourse) {{
    const radios = Array.from(document.querySelectorAll('input[type="radio"]'))
      .map((radio) => {{
        const label = radio.labels && radio.labels[0];
        const name = label ? label.textContent.trim() : '';
        return {{radio, name, price: priceOf(name)}};
      }})
      .filter((item) => item.price && item.price > 0 && !item.radio.disabled)
      .sort((a, b) => a.price - b.price);
    if (radios.length) {{
      radios[0].radio.checked = true;
      radios[0].radio.dispatchEvent(new Event('change', {{bubbles: true}}));
      cheapestCourse = {{name: radios[0].name, price_per_person: radios[0].price}};
    }}
  }}
  if (!cheapestCourse) {{
    const cards = Array.from(document.querySelectorAll('.booking-choice__item'))
      .map((card) => {{
        const priceText = card.querySelector('.booking-choice__price-num')?.textContent || '';
        const name = card.querySelector('.booking-choice__course-name')?.textContent?.trim() || '';
        const button = card.querySelector('button[type="button"].js-form-upd-trigger');
        return {{button, name, price: priceOf(priceText)}};
      }})
      .filter((item) => item.button && item.price && item.price > 0)
      .sort((a, b) => a.price - b.price);
    if (cards.length) {{
      cards[0].button.click();
      cheapestCourse = {{name: cards[0].name, price_per_person: cards[0].price}};
    }}
  }}
  if (!cheapestCourse && isTableCheck) {{
    const tableCheckCourses = Array.from(document.querySelectorAll(
      'input[type="checkbox"][name*="orders_attributes"]'
    )).map((checkbox) => {{
      const row = checkbox.closest('.row');
      const name = row?.querySelector('.menu-item-name:not(.hidden-xs)')?.textContent?.trim()
        || row?.querySelector('.menu-item-name')?.textContent?.trim() || '';
      const priceText = row?.querySelector('.menu-item-price-value')?.textContent || '';
      return {{checkbox, name, price: priceOf(priceText)}};
    }}).filter((item) => item.price && item.price > 0 && !item.checkbox.disabled)
      .sort((a, b) => a.price - b.price);
    if (tableCheckCourses.length) {{
      const choice = tableCheckCourses[0];
      if (!choice.checkbox.checked) choice.checkbox.click();
      cheapestCourse = {{name: choice.name, price_per_person: choice.price}};
    }}
  }}
  const missing = specs.filter(([key, , , required]) => required && !populated[key])
    .map(([key]) => key);
  if (!requiresSplitName &&
      !populated.full_name && !(populated.last_name && populated.first_name)) {{
    missing.unshift('name');
  }}
  return {{
    populated,
    missing,
    cheapest_course: cheapestCourse
  }};
}})()
"""


def fill_contact_and_cheapest_course(
    profile: BookingContactProfile,
    page: LocalChromePage | None = None,
) -> FormFillResult:
    if not profile.complete:
        raise ValueError("The trip booking-contact profile is incomplete.")
    active_page = page or LocalChromePage()
    raw = active_page.evaluate(_fill_script(profile))
    if isinstance(active_page, LocalChromePage):
        hostname = active_page.evaluate("location.hostname")
        if hostname == "yoyaku.tabelog.com":
            def hiragana(value: str) -> str:
                return "".join(
                    chr(ord(char) - 0x60) if "ァ" <= char <= "ヶ" else char
                    for char in value
                )

            selected_phone = profile.japanese_phone or profile.phone
            digits = "".join(char for char in selected_phone if char.isdigit())
            if len(digits) == 11:
                phone = f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"
            elif len(digits) == 10:
                phone = f"{digits[:2]}-{digits[2:6]}-{digits[6:]}"
            else:
                phone = digits
            values = {
                "sei": profile.last_name,
                "mei": profile.first_name,
                "sei_kana": hiragana(profile.last_name_kana),
                "mei_kana": hiragana(profile.first_name_kana),
                "tel": phone,
                "mail_address": profile.email,
            }
            for name, value in values.items():
                active_page.insert_text(f'[name="{name}"]', value)
    return FormFillResult(
        populated=raw.get("populated", {}),
        missing=raw.get("missing", []),
        cheapest_course=raw.get("cheapest_course"),
    )
