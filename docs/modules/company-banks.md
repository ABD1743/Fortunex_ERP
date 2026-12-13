# Companies' Bank Accounts

**Status:** Built, 13 December 2026. **Screen:** Administration → Companies and banks. **Code:** `backend/fortunex/modules/masters` (`company_banks.py`, `domain/banking.py`), `frontend/web/src/modules/administration`.

Where each selling entity is paid and pays from. Invoices and payments read these accounts later; a wrong one sends money to a stranger, so the rules are strict.

## Rules

1. **Two people.** Whoever enters or changes the details cannot verify them. The database refuses it too.
2. **A change needs a new check.** A new bank, SWIFT code, account number, IBAN, account holder or currency removes the verification. Address, branch and use do not.
3. **Only verified, active accounts may go on a document.** Modules that print bank details must filter on this.
4. **Numbers are encrypted** (`FIELD_ENCRYPTION_KEYS`) and shown as the last four characters. Seeing a full number needs `masters.view_bank_numbers`, and each look is in the audit trail. The audit trail itself never contains a number.
5. One row per account and currency. An empty currency means the bank's document does not state one.
6. One default account for buyers' payments per company and currency.
7. The SWIFT code's form and the IBAN's check digits are checked. When an IBAN does not contain the account number, the account is marked: one of the two is probably wrong.

The bank itself is a party with role `BANK`; its code is the first eight characters of the SWIFT code. It is created with the first account and needs no approval of its own, because it is only used through a verified account.

## AI automation analysis (ADR-0002)

| Question | Answer |
|---|---|
| Can AI fill it? | It could read a bank's letter, but there are few accounts and they rarely change. Reading the workbook needs no model |
| Autonomy | L0. Bank details are never entered or verified by AI, and numbers are never sent to a model |

## Permissions

| Code | Given at first to |
|---|---|
| `masters.manage_company_banks` | Accounts Head, Commercial Head |
| `masters.verify_company_banks` | Accounts Head, Management |
| `masters.view_bank_numbers` | Accounts Head, Commercial Head, Management |

Everyone signed in sees the banks of their own companies with masked numbers. A permission counts in the company the account belongs to, not in the selected one.

## API

`GET, POST /api/v1/masters/company-banks` · `PATCH …/{id}` · `POST …/{id}/verify` · `POST …/{id}/numbers` (full numbers; recorded)

## Entering the accounts from the Excel workbook

One sheet per company. An empty row separates two accounts. The company is found by the account holder or the sheet's name.

```powershell
.venv\Scripts\python manage.py import_company_banks "C:\path\banks.xlsx" --email accounts.head@fortunex.example
```

This only shows what would be entered, with masked numbers. Add `--apply` to save. Repeating it is safe: known accounts are skipped, and an account entered earlier without a number gets its number. `--skip-account-numbers` enters the banks only. `--company "SHEET=CODE"` names the company of a sheet that does not say it.

The workbook holds real account numbers. Never put it in the repository.

## The encryption key

Create one with the command in `backend/.env.example`. In Azure it is the Key Vault secret `field-encryption-keys`. To rotate, put the new key first and keep the old one after a comma; a value is written with the new key when it is next changed. **A lost key cannot be replaced:** the numbers would have to be entered again.
