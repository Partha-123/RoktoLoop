# API reference

Base path `/api`. JSON in and out. Every `POST/PUT/PATCH/DELETE` must send the header `x-requested-with: roktoloop` (CSRF protection). Sessions use an httpOnly cookie set by `/api/auth/login`.

Errors look like `{"detail": {"code": "SOME_CODE", ...}}`. The frontend turns codes into Bangla/English text (`frontend/src/i18n`).

Interactive docs with request/response schemas: run the API locally and open http://127.0.0.1:8000/api/docs (hidden in production).

Generated from the running API's OpenAPI schema on 28 Nov 2026: **50 endpoints**.


## admin

| Method | Path | What | Who / notes |
| --- | --- | --- | --- |
| GET | `/api/admin/audit` | Audit | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| GET | `/api/admin/overview` | Overview | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| GET | `/api/admin/policy` | Get Policy | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| GET | `/api/admin/requests` | Requests | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| GET | `/api/admin/requests/{rid}/fulfilment` | Fulfilment | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| GET | `/api/admin/users` | Users | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| PATCH | `/api/admin/hospitals/{hid}` | Edit Hospital | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| PATCH | `/api/admin/policy` | Set Policy | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| PATCH | `/api/admin/users/{uid}` | Patch User | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| POST | `/api/admin/hospitals` | Add Hospital | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| POST | `/api/admin/requests/{rid}/recalculate` | Recalculate | admin (volunteers: overview, requests, review, fulfilment, policy read) |
| POST | `/api/admin/requests/{rid}/review` | Review | admin (volunteers: overview, requests, review, fulfilment, policy read) |

## auth

| Method | Path | What | Who / notes |
| --- | --- | --- | --- |
| GET | `/api/auth/me` | Me | signed in |
| PATCH | `/api/auth/me` | Update Me | signed in |
| POST | `/api/auth/forgot` | Forgot | anyone · same answer whether or not the email exists |
| POST | `/api/auth/login` | Login | anyone · 10 per 15 min |
| POST | `/api/auth/logout` | Logout | signed in |
| POST | `/api/auth/logout-all` | Logout All | signed in · signs out every device |
| POST | `/api/auth/register` | Register | anyone · rate limited 5/h |
| POST | `/api/auth/reset` | Reset | token from email · signs out all sessions |

## donor

| Method | Path | What | Who / notes |
| --- | --- | --- | --- |
| DELETE | `/api/donor/profile` | Delete Profile | signed-in user |
| GET | `/api/donor/alerts` | My Alerts | signed-in user |
| GET | `/api/donor/profile` | Get Profile | signed-in user |
| GET | `/api/me/contributions` | My Contributions | signed in |
| POST | `/api/alerts/{alert_id}/delivered` | Alert Delivered | signed-in user |
| POST | `/api/alerts/{alert_id}/respond` | Alert Respond | signed-in user |
| POST | `/api/alerts/{alert_id}/viewed` | Alert Viewed | signed-in user |
| PUT | `/api/donor/profile` | Put Profile | signed-in user |

## notifications

| Method | Path | What | Who / notes |
| --- | --- | --- | --- |
| GET | `/api/notifications` | List Notifications | signed-in user |
| POST | `/api/notifications/read-all` | Read All | signed-in user |
| POST | `/api/push/subscribe` | Subscribe | signed-in user |
| POST | `/api/push/unsubscribe` | Unsubscribe | signed-in user |

## public

| Method | Path | What | Who / notes |
| --- | --- | --- | --- |
| GET | `/api/donors/availability` | Availability | anyone |
| GET | `/api/health` | Health | anyone |
| GET | `/api/hospitals` | Hospitals | anyone |
| GET | `/api/hospitals/{hid}` | Hospital | anyone |
| GET | `/api/meta` | Meta | anyone |
| GET | `/api/stats` | Stats | anyone |

## requests

| Method | Path | What | Who / notes |
| --- | --- | --- | --- |
| GET | `/api/me/requests` | My Requests | signed in |
| GET | `/api/requests` | List Open | anyone · no personal data |
| GET | `/api/requests/{rid}` | Detail | anyone; phones only for participants |
| GET | `/api/requests/{rid}/contributions` | Request Contributions | requester, staff |
| GET | `/api/requests/{rid}/progress` | Progress | anyone · required/confirmed/pending/remaining |
| PATCH | `/api/contributions/{cid}` | Change Units | that donor · change bags |
| POST | `/api/contributions/{cid}/status` | Change Status | donor cancels own; requester/staff confirm, mark donated, reject |
| POST | `/api/requests` | Create | signed in · 6/h · AI-3 may ask to confirm not a duplicate |
| POST | `/api/requests/extract` | Extract Request | signed in · AI-1, never invents fields |
| POST | `/api/requests/{rid}/cancel` | Cancel | requester, admin |
| POST | `/api/requests/{rid}/contributions` | Contribute | compatible eligible donor · locked, over-commit safe |
| POST | `/api/requests/{rid}/verify` | Verify | hospital staff, volunteer, admin |
