"""
ERP & Office Accounts Domain Knowledge Base for AI Computer-Use Agent.
Contains complete architecture, page navigation, form schemas, keyboard shortcuts,
and visual element patterns for the 'Office Accounts' and 'Currency Accounting' ERP system.
"""

from typing import Any, Dict, List, Optional

ERP_SYSTEM_METADATA = {
    "system_name": "Office Accounts & Currency Accounting (Shree Shubh Travel / YTSK)",
    "local_base_url": "http://localhost/Office%20Accounts/",
    "cloud_base_url": "https://accounts.shreeshubhtravel.com/",
    "currency_module_path": "currency/currency.php",
    "currency_local_url": "http://localhost/currency/accounting.php",
    "admin_dashboard_path": "public/admin.php",
    "accountant_dashboard_path": "public/accountant.php",
    "login_path": "public/login.php",
}

# Currency Accounting Field & Keyboard Flow
CURRENCY_ACCOUNTING_KNOWLEDGE = {
    "module_name": "Currency Exchange & Accounting",
    "target_files": [
        "currency/currency.php",
        "currency/templates/entry_tab.php",
        "currency/templates/sell_drawer.php",
        "currency/templates/ledger_tab.php",
    ],
    "modes": {
        "BUY": {
            "aliases": ["buy", "purchase", "kharid", "kharidna", "khareed", "inward"],
            "title": "Buy Currency Transaction",
            "mode_pill_text": "BUY",
            "mode_toggle_shortcut": ["ctrl", "space"],
            "save_shortcut": ["ctrl", "enter"],
            "submit_button_text": "Preview Buy Entry",
        },
        "SELL": {
            "aliases": ["sell", "sale", "bech", "bechna", "outward"],
            "title": "Sell Currency Transaction",
            "mode_pill_text": "SELL",
            "drawer_button_id": "toggleSellDrawerBtn",
            "drawer_button_text": "Sell Currency",
            "save_shortcut": ["ctrl", "enter"],
        }
    },
    "tabs": [
        {"name": "Accounting Entry", "data_tab": "tab-entry", "keywords": ["accounting entry", "entry", "buy entry"]},
        {"name": "Recent Ledger", "data_tab": "tab-ledger", "keywords": ["recent ledger", "ledger", "daily ledger"]},
        {"name": "Sales Analysis", "data_tab": "tab-sales-analysis", "keywords": ["sales analysis", "analysis"]},
        {"name": "Currency Master", "data_tab": "tab-currency", "keywords": ["currency master", "master"]},
    ],
    "table_fields": [
        {
            "col_name": "Currency",
            "selector": "input.currency-search-input",
            "placeholder": "Type currency...",
            "description": "Autocomplete currency search input (e.g. AED, USD, EUR, SAR)",
        },
        {
            "col_name": "Type",
            "selector": "input.txn-type-field",
            "values": ["BUY", "SELL"],
        },
        {
            "col_name": "Currency Amount",
            "selector": "input[name='currency_amount[]']",
            "placeholder": "0",
            "description": "Quantity of foreign currency to buy/sell (e.g. 500)",
        },
        {
            "col_name": "Rate (INR)",
            "selector": "input[name='rate_inr[]']",
            "placeholder": "0",
            "description": "Exchange rate per unit in Indian Rupees (e.g. 24.5)",
        },
        {
            "col_name": "INR Value",
            "selector": "input.line-inr-display",
            "description": "Auto-calculated Total = Amount * Rate (e.g. 500 * 24.5 = 12,250)",
        },
    ],
    "action_buttons": [
        {"id": "saveTransactionBtn", "text": "Preview Buy Entry", "shortcut": ["ctrl", "enter"]},
        {"id": "addRowBtn", "text": "+ Add Currency Line", "shortcut": ["ctrl", "shift", "n"]},
        {"id": "saveDepositBtn", "text": "Save Deposit", "shortcut": ["ctrl", "shift", "d"]},
        {"id": "saveBankBtn", "text": "Save Bank Settlement", "shortcut": ["ctrl", "shift", "k"]},
        {"id": "saveAdjustmentBtn", "text": "Save Adjustment", "shortcut": ["ctrl", "shift", "j"]},
    ],
    "supported_currencies": {
        "AED": {"name": "UAE Dirham", "flag": "🇦🇪", "typical_rate": 22.50},
        "USD": {"name": "US Dollar", "flag": "🇺🇸", "typical_rate": 83.50},
        "EUR": {"name": "Euro", "flag": "🇪🇺", "typical_rate": 90.00},
        "SAR": {"name": "Saudi Riyal", "flag": "🇸🇦", "typical_rate": 22.20},
        "GBP": {"name": "British Pound", "flag": "🇬🇧", "typical_rate": 105.00},
        "THB": {"name": "Thai Baht", "flag": "🇹🇭", "typical_rate": 2.30},
        "SGD": {"name": "Singapore Dollar", "flag": "🇸🇬", "typical_rate": 62.00},
        "KWD": {"name": "Kuwaiti Dinar", "flag": "🇰🇼", "typical_rate": 272.00},
        "QAR": {"name": "Qatari Riyal", "flag": "🇶🇦", "typical_rate": 22.90},
        "OMR": {"name": "Omani Rial", "flag": "🇴🇲", "typical_rate": 216.00},
        "CAD": {"name": "Canadian Dollar", "flag": "🇨🇦", "typical_rate": 61.00},
        "AUD": {"name": "Australian Dollar", "flag": "🇦🇺", "typical_rate": 54.00},
        "MYR": {"name": "Malaysian Ringgit", "flag": "🇲🇾", "typical_rate": 18.00},
        "JPY": {"name": "Japanese Yen", "flag": "🇯🇵", "typical_rate": 0.55},
    }
}


def get_erp_system_prompt_addition() -> str:
    """Returns domain knowledge text to inject into the Gemini Vision system prompt."""
    return """
SPECIALIZED DOMAIN KNOWLEDGE - OFFICE ACCOUNTS & CURRENCY ERP SYSTEM:
You are specifically trained on the user's proprietary Office Accounts & Currency ERP system.
Key Portals:
- Main URL: https://accounts.shreeshubhtravel.com/ or local http://localhost/Office%20Accounts/
- Currency Accounting Portal: /currency/currency.php (also accessible via sidebar link 'Currency Exchange')
- Daily Ledger: /public/admin.php or /public/accountant.php (columns: Date, Opening, Sale, Cash Deposit, Commission, Closing, Debtors, Cash in Hand)

When user instructs Currency Accounting actions (e.g. 'currency accounting open karo and usme aed 500 24.5 ke rate se purchase karo'):
1. BROWSER REUSE: If an existing browser (Chrome/Edge) is already open with the accounts portal or currency page, REUSE IT directly! Do not launch duplicate browser instances.
2. NAVIGATION:
   - If current screen is already on 'currency.php' or 'Currency Exchange', locate the 'Accounting Entry' tab.
   - If not on currency page, click 'Currency Exchange' link in sidebar or navigate to 'currency/currency.php'.
3. MODE SELECTION (BUY vs SELL):
   - 'purchase' / 'buy' / 'kharidna' -> BUY mode (default tab-entry). Ensure BUY mode is active.
   - 'sell' / 'sale' / 'bechna' -> Click 'Sell Currency' drawer button or use shortcut Ctrl+Space.
4. FORM DATA ENTRY:
   - Currency Input Field ('Type currency...'): Click it and TYPE_TEXT the currency code (e.g. 'AED'), then press 'enter' or 'tab'.
   - Currency Amount Field: Click it and TYPE_TEXT the quantity (e.g. '500').
   - Rate (INR) Field: Click it and TYPE_TEXT the exchange rate (e.g. '24.5').
5. RECORD TRANSACTION:
   - Press HOTKEY ['ctrl', 'enter'] or CLICK the button 'Preview Buy Entry' / 'Save Transaction'.
   - When entry is recorded, emit COMPLETE_TASK with the summary.
"""
