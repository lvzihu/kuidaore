# Japanese reservation-provider readiness

Updated: 2026-08-07

## Goal

Collect reusable booking information once, establish provider accounts in the
user's browser, and prevent field-by-field interruptions during a real booking.
Kuidaore stores contact/profile data locally but never stores passwords,
verification codes, or payment-card data.

## Audited field matrix

| Field | Tabelog | Hot Pepper / Recruit | OMAKASE | Kuidaore storage |
|---|---|---|---|---|
| First and last name | Required for booking | Reusable member contact | Required real name | Local private profile |
| Kana name | Common booking requirement | Required on the validated guest request form | Not shown on English signup | Local private profile |
| Latin-letter name | Not normally separate | Provider/account dependent | Separate optional fields | Local private profile |
| Email | Confirmation/contact | Account and confirmation | Account and confirmation | Local private profile |
| Phone | Booking contact | Reusable member contact | Required phone-call verification with country code | Local private profile |
| Japanese phone override | Some domestic-only forms | Provider dependent | International country selector supported | Local private profile, optional |
| Residence country/area | Not part of standard contact | Not required on the validated guest form | Required | Local private profile |
| Preferred language | Not part of standard contact | Not required on the validated guest form | Required | Local private profile |
| Postal/address | Not part of standard contact | Not required on the validated guest form | Not on current public signup | Local private profile, optional |
| Password / federated login | Authentication service | Recruit ID/provider login | Password or federated login | Provider/Chrome only |
| SMS/phone verification | Sometimes at account level | Provider dependent | Required phone-call verification | User completes live; never stored |
| Credit card / CVC | Provider/restaurant dependent | Provider/restaurant dependent | Account terms and many bookings require card data | Provider or Chrome autofill only |
| Course, requests, allergies | Reservation-specific | Reservation-specific | Restaurant-specific | Per booking, not identity profile |

Evidence:

- Tabelog documents login/account email verification and says logged-in booking
  confirmations use the saved online-reservation contact email. Its booking
  flow requires date, time, party composition, seat/course, and required
  contact information.
- Hot Pepper's validated guest-request flow for Hong Kong Monogatari Yotsuya
  requires family/given name, both kana names, reachable phone, and email. It
  does not require an address, login, or payment. This provider path is a
  reservation request that the restaurant confirms by the next business day.
- The current OMAKASE signup form visibly requires email, password, real first
  and last name, phone-call verification, residence area, and language. It also
  offers optional separate Latin-letter name fields. Its terms identify card
  data as registration/payment information; restaurant pages can also charge a
  per-seat reservation fee and restaurant-specific cancellation fees.
- A live signed-in check on 2026-08-07 confirmed that the Chrome session is
  reusable without exposing credentials. Restaurant pages reveal course price,
  booking-window dates, next-release timing, and whether any reservation entry
  exists. Opening the exact date/time calendar redirected a new account to its
  Payment methods page: OMAKASE requires the user to register a card directly
  with OMAKASE before detailed inventory can be viewed. Kuidaore never enters
  or stores that card.
- After the user-owned card was saved, a live read-only check exposed an exact
  two-person slot, course price, per-seat reservation fee, and full
  cancellation schedule. OMAKASE holds a selected slot temporarily on its
  final confirmation page. Kuidaore must treat that countdown as reversible
  inventory state, leave every confirmation checkbox empty, and never click
  "Complete reservation" without the separate submission gate.
- Booker inspection now persists up to 20 visibly verified alternatives with
  date, time, and party-size range, plus booking-window and next-release
  timing. The dashboard shows the nearest six so a scarce restaurant can be
  rescheduled without repeating discovery.
- Pokémon Cafe's official reservation terms explicitly prohibit reservations
  made on behalf of another party. Kuidaore therefore classifies that provider
  as manual-only: discovery may return its official URL, but staging and
  submission are blocked in code.
- TableCheck's audited guest form supports booking without creating an account.
  It requires first name, last name, mobile phone, and email. Account creation
  and venue marketing are optional, while selected courses may require a card;
  Kuidaore leaves both optional checkboxes off and recognizes TableCheck's
  priced course controls under the cheapest-course policy.

Official references:

- https://help.tabelog.com/ネット予約の方法を知りたい-64ce834dee1c18001bdb9ed0
- https://help.tabelog.com/新規登録できない-64ce834dee1c18001bdb9e7c
- https://www.hotpepper.jp/doc/member/
- https://omakase.in/en/users/sign_up
- https://reserve.pokemon-cafe.jp/
- https://www.tablecheck.com/en/shops/81-tokyo/reserve

## Account setup checklist (user-owned)

1. Create or sign into Tabelog, Hot Pepper/Recruit, and OMAKASE in the Chrome
   profile Kuidaore will copy.
2. Complete each provider's email, SMS, or phone verification personally.
3. Save contact/address data in the provider when offered.
4. Save payment data only in the provider or Chrome autofill; do not enter it
   into Kuidaore.
5. OMAKASE identity fields remain in the provider account; they do not need to
   be duplicated in Kuidaore's normal Booking Profile UI.
6. Run a read-only provider readiness check before the first real reservation.

## Implemented readiness layer

- The dashboard stores user-confirmed account/payment readiness as booleans and
  a timestamp. It never reads or stores credentials.
- Deterministic provider fixtures cover Tabelog, Hot Pepper, OMAKASE, and
  TableCheck field contracts and their current live-validation depth.
- The form adapter supports only fields and cheapest-course controls observed
  in those contracts.
- CAPTCHA, OTP, login, payment completion, profile transmission to a new
  destination, final submission, and cancellation remain explicit handoffs.
