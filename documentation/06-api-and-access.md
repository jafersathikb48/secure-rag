# API and access

The full list of routes is at `/docs` while the app is running. The main ones:

| Route | Purpose |
|---|---|
| `POST /api/v1/auth/register`, `/verify-otp`, `/resend-otp`, `/login` | Sign-up with an e-mailed code, and sign-in |
| `GET /api/v1/admin/pending`, `POST /api/v1/admin/approve` | Approving accounts |
| `POST /api/v1/ingest-document`, `/ingest-text` | Adding a file or text |
| `GET` and `DELETE /api/v1/documents/{org_id}/{doc_id}` | Reading or deleting a document |
| `POST /api/v1/query-verify` | Asking a question |
| `/api/v1/conversations` | Listing, opening, renaming and deleting chats |

## Accounts

A new account goes from `unverified` to `pending` after the e-mailed code, and to `approved` when an administrator accepts it. Passwords are hashed with PBKDF2-HMAC-SHA256, a random salt and 100,000 rounds. Sign-in returns a token signed with HS256 that lasts 7 days.

Every API route except sign-up and sign-in needs the token of an approved account, and the user and organization in the request must match it.

| Role | Can do |
|---|---|
| Member | Read, add and delete documents in their own organization, and see their own chats |
| Organization administrator | Also approve accounts and delete the collection of that organization |
| Platform administrator (`admin` in `default_org`) | Everything, in every organization |

`ALLOW_UNAUTHENTICATED_DEV=true` turns the token check off. It exists for the older tests, so leave it unset anywhere else.

## Chat history

Conversations and messages are stored in `storage_data/auth.db`, in plain text, with the check results of each answer. A chat can only be opened by its owner in the same organization.
