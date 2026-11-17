"""
Business profile: RESTAURANT (small counter-service restaurant, like a taco shop)

This file describes what a typical small restaurant's bank and credit card
activity looks like. The fake data generator reads it.

To add a new business type later (retail, contractor, salon), copy this file,
rename it (for example "salon.py"), and change the vendors and amounts.

How to read the vendor lists:
  description: what the bank statement shows. Codes in curly braces are filled
               in with random letters and numbers so names look messy and real:
                 {CITY}  short city name, like SLO for San Luis Obispo
                 {id}    random letters and numbers, like K7Q2M9XD
                 {ref3}  random 3 digit number, {ref4} random 4 digit number
                 {date6} the transaction date as YYMMDD
  account:     "checking" or "card"
  category:    the correct category (this goes into the answer key)
  amount:      [lowest, highest] in dollars. Picked at random in that range.
  direction:   "out" for money spent, "in" for money received

All names marked "made up" are invented businesses. Big national companies
(PG&E, Gusto, DoorDash, and so on) appear the way they would on any statement.
"""

PROFILE = {
    "label": "Restaurant",

    # Starting balances for the first month
    "checking_opening_balance": "24815.42",
    "card_opening_balance_owed": "3412.55",

    # Fake masked account numbers shown on statements (never real)
    "checking_mask": "xxxx4417",
    "card_mask": "xxxx9032",

    # Total card sales deposited per month, in dollars (picked at random in range)
    "monthly_card_sales": [56000, 64000],
    # Days the restaurant is closed (0 = Monday ... 6 = Sunday). No deposit next day.
    "closed_weekdays": [0],

    # Things that happen on a schedule every month
    "scheduled": [
        {"key": "square", "schedule": "daily_open", "account": "checking", "direction": "in",
         "description": "SQUARE INC DES:SQ{date6} ID:{id}", "category": "Sales"},
        {"key": "doordash", "schedule": "weekly", "weekday": 1, "account": "checking", "direction": "in",
         "description": "DOORDASH, INC. DES:PAYOUT ID:{id}", "category": "Delivery App Sales",
         "amount": [1100, 2100]},
        {"key": "ubereats", "schedule": "weekly", "weekday": 3, "account": "checking", "direction": "in",
         "description": "UBER USA 6787 DES:EATS PAYOUT ID:{id}", "category": "Delivery App Sales",
         "amount": [700, 1500]},
        {"key": "rent", "schedule": "monthly", "day": 1, "account": "checking", "direction": "out",
         "description": "ACH DEBIT {CITY} PROPERTY MGMT LLC RENT {ref4}", "category": "Rent",
         "amount": [6500, 6500]},  # made up landlord
        {"key": "insurance", "schedule": "monthly", "day": 3, "account": "checking", "direction": "out",
         "description": "STATE FARM RO 27 SFPP ID:{id}", "category": "Insurance",
         "amount": [412.18, 412.18]},
        {"key": "workcomp", "schedule": "monthly", "day": 4, "account": "checking", "direction": "out",
         "description": "EMPLOYERS INS PREM DES:WC ID:{id}", "category": "Insurance",
         "amount": [286.40, 286.40]},
        {"key": "garbage", "schedule": "monthly", "day": 5, "account": "checking", "direction": "out",
         "description": "{CITY} GARBAGE CO WEB PMT {ref4}", "category": "Utilities",
         "amount": [185, 240]},
        {"key": "internet", "schedule": "monthly", "day": 7, "account": "card", "direction": "out",
         "description": "CHARTER SPECTRUM 855-707-7328 MO", "category": "Utilities",
         "amount": [149.99, 149.99]},
        {"key": "water", "schedule": "monthly", "day": 9, "account": "checking", "direction": "out",
         "description": "CITY OF {CITY} UTIL BILL PAY {ref4}", "category": "Utilities",
         "amount": [210, 390]},
        {"key": "gas", "schedule": "monthly", "day": 12, "account": "checking", "direction": "out",
         "description": "SOCALGAS DES:PAID SCGC ID:{id}", "category": "Utilities",
         "amount": [280, 520]},
        {"key": "payroll", "schedule": "semimonthly", "account": "checking", "direction": "out",
         "description": "GUSTO DES:NET {date6} ID:{id}", "category": "Payroll",
         "amount": [10800, 12400]},
        {"key": "payroll_tax", "schedule": "semimonthly", "account": "checking", "direction": "out",
         "description": "GUSTO DES:TAX {date6} ID:{id}", "category": "Payroll Taxes",
         "amount": [2900, 3400]},
        {"key": "pge", "schedule": "monthly", "day": 18, "account": "checking", "direction": "out",
         "description": "PG&E WEB ONLINE DES:WEB ONLINE ID:{id}", "category": "Utilities",
         "amount": [950, 1450]},
        {"key": "bank_fee", "schedule": "monthly", "day": "last", "account": "checking", "direction": "out",
         "description": "MONTHLY MAINTENANCE FEE", "category": "Bank and Card Fees",
         "amount": [25, 25]},
    ],

    # The credit card is paid from checking on this day each month.
    # It pays off the balance owed at the end of the previous month.
    "card_payment": {
        "day": 22,
        "checking_description": "CARD SERVICES DES:AUTOPAY ID:{id}",
        "card_description": "AUTOPAY PAYMENT THANK YOU",
        "category": "Credit Card Payment (Transfer)",
    },

    # Everyday purchases. The generator picks from these at random (weight = how
    # often) until it reaches the number of transactions you asked for.
    "everyday": [
        {"key": "sysco", "weight": 3, "account": "card", "description": "SQ *SYSCO FOODS 8834",
         "category": "Food Costs", "amount": [1400, 2800]},
        {"key": "usfoods", "weight": 4, "account": "checking", "description": "US FOODS DES:CHEMPAY ID:{id}",
         "category": "Food Costs", "amount": [1500, 3000]},
        {"key": "produce", "weight": 2, "account": "card", "description": "SQ *{CITY} FARMERS PRODUCE",
         "category": "Food Costs", "amount": [120, 380]},  # made up
        {"key": "tortilla", "weight": 3, "account": "card", "description": "SQ *LA PALMA TORTILLERIA",
         "category": "Food Costs", "amount": [85, 260]},  # made up
        {"key": "costco", "weight": 2, "account": "card", "description": "COSTCO WHSE #{ref4}",
         "category": "Food Costs", "amount": [180, 650]},
        {"key": "smartfinal", "weight": 2, "account": "card", "description": "SMART&FINAL #{ref3} {CITY}",
         "category": "Food Costs", "amount": [60, 240]},
        {"key": "amazon", "weight": 2, "account": "card", "description": "AMZN Mktp US*{id}",
         "category": "Supplies", "amount": [25, 180]},
        {"key": "webstaurant", "weight": 1, "account": "card", "description": "WEBSTAURANTSTORE.COM",
         "category": "Supplies", "amount": [60, 320]},
        {"key": "localsupply", "weight": 1, "account": "card", "description": "SQ *{CITY} RESTAURANT SUPPLY",
         "category": "Supplies", "amount": [45, 210]},  # made up
        {"key": "homedepot", "weight": 1, "account": "card", "description": "THE HOME DEPOT #{ref4}",
         "category": "Repairs", "amount": [30, 190]},
        {"key": "hvac", "weight": 0.5, "account": "card", "description": "SQ *CENTRAL COAST HVAC",
         "category": "Repairs", "amount": [180, 640]},  # made up
    ],

    # One-time purchases. "month" counts from 1 (1 = first month generated).
    "one_time": [
        {"month": 2, "day": 14, "account": "card", "description": "IN *COASTAL KITCHEN EQUIPMENT",
         "category": "Equipment", "amount": 2180.00,
         "note": "New flat-top griddle"},  # made up
    ],

    # ---------------- Planted problems (for testing the agents) ----------------

    # Personal purchases on the business card. Correct category: Owner Personal.
    "personal": [
        {"month": 1, "day": 10, "description": "TRADER JOE S #{ref3} {CITY}", "amount": 64.37,
         "note": "Personal groceries on the business card"},
        {"month": 2, "day": 6, "description": "NETFLIX.COM 866-579-7172 CA", "amount": 22.99,
         "note": "Personal streaming subscription on the business card"},
        {"month": 3, "day": 19, "description": "TARGET 000{ref4} {CITY}", "amount": 87.42,
         "note": "Personal shopping on the business card"},
    ],

    # A vendor whose name gives no clue what it is.
    "unclear_vendor": {
        "month": 2, "day": 21, "account": "card", "description": "POS 4471 JMK ENT LLC 805",
        "category": "Repairs", "amount": 1240.00,
        "note": "Really a walk-in cooler repair company. The name does not say so.",
    },

    # A refund from a supplier (money coming back in).
    "refund": {
        "month": 3, "day": 11, "account": "card", "description": "SQ *SYSCO FOODS 8834 RETURN",
        "category": "Food Costs", "amount": 214.60,
        "note": "Refund for a returned case of spoiled produce. Reduces Food Costs.",
    },

    # Duplicate charges: the vendor is charged twice on the same day for the same amount.
    "duplicates": [
        {"month": 1, "account": "checking", "vendor_key": "usfoods"},
        {"month": 3, "account": "card", "vendor_key": "amazon"},
    ],
}
