"""
Business profile: CONTRACTOR (small plumbing or trades company with work vans)

Read tools/profiles/restaurant.py first. It explains every field.
This profile is built for STRESS TESTING: it includes harder traps than the
restaurant (personal purchases that look like business ones, a Venmo payment
to a person, a truck down payment, vendor spelling variants, and a real
same-day pair of orders that is NOT a duplicate).

All names marked "made up" are invented businesses or people.
"""

PROFILE = {
    "label": "Contractor (plumbing)",

    "checking_opening_balance": "52240.17",
    "card_opening_balance_owed": "4118.62",
    "checking_mask": "xxxx2281",
    "card_mask": "xxxx5506",

    # Card payments from customers, paid out by the processor on business days
    "monthly_card_sales": [64000, 72000],
    "closed_weekdays": [5, 6],  # Saturday and Sunday: no payout the next day

    "scheduled": [
        {"key": "stripe", "schedule": "daily_open", "account": "checking", "direction": "in",
         "description": "STRIPE DES:TRANSFER ID:{id}", "category": "Service Revenue"},
        {"key": "checks", "schedule": "weekly", "weekday": 3, "account": "checking", "direction": "in",
         "description": "MOBILE DEPOSIT REF NUMBER {ref4}{ref4}", "category": "Service Revenue",
         "amount": [2000, 6000]},
        {"key": "rent", "schedule": "monthly", "day": 1, "account": "checking", "direction": "out",
         "description": "ACH DEBIT {CITY} COMMERCE PARK LLC ID:{id}", "category": "Rent",
         "amount": [4850, 4850]},  # made up landlord
        {"key": "gl_ins", "schedule": "monthly", "day": 2, "account": "checking", "direction": "out",
         "description": "NEXT INSURANCE DES:PREMIUM ID:{id}", "category": "Insurance",
         "amount": [612.40, 612.40]},
        {"key": "wc_ins", "schedule": "monthly", "day": 3, "account": "checking", "direction": "out",
         "description": "STATE COMP INS FUND DES:PREMIUM ID:{id}", "category": "Insurance",
         "amount": [1140.00, 1140.00]},
        {"key": "auto_ins", "schedule": "monthly", "day": 6, "account": "checking", "direction": "out",
         "description": "PROGRESSIVE INS DES:AUTOPAY ID:{id}", "category": "Insurance",
         "amount": [884.15, 884.15]},
        {"key": "verizon", "schedule": "monthly", "day": 8, "account": "card", "direction": "out",
         "description": "VZWRLSS*MY VZ VB P", "category": "Phone and Software",
         "amount": [412.80, 412.80]},
        {"key": "housecall", "schedule": "monthly", "day": 10, "account": "card", "direction": "out",
         "description": "HOUSECALL PRO", "category": "Phone and Software",
         "amount": [189.00, 189.00]},
        {"key": "qbo", "schedule": "monthly", "day": 11, "account": "card", "direction": "out",
         "description": "INTUIT *QBOOKS ONLINE", "category": "Phone and Software",
         "amount": [90.00, 90.00]},
        {"key": "google_ads", "schedule": "monthly", "day": 13, "account": "card", "direction": "out",
         "description": "GOOGLE *ADS{ref4}", "category": "Advertising",
         "amount": [600, 1100]},
        {"key": "yelp", "schedule": "monthly", "day": 14, "account": "card", "direction": "out",
         "description": "YELP INC 877-767-9357", "category": "Advertising",
         "amount": [350, 350]},
        {"key": "payroll", "schedule": "semimonthly", "account": "checking", "direction": "out",
         "description": "ADP WAGE PAY DES:WAGE PAY ID:{id}", "category": "Payroll",
         "amount": [16000, 19000]},
        {"key": "payroll_tax", "schedule": "semimonthly", "account": "checking", "direction": "out",
         "description": "ADP TAX DES:ADP TAX ID:{id}", "category": "Payroll Taxes",
         "amount": [4200, 5200]},
        {"key": "pge", "schedule": "monthly", "day": 16, "account": "checking", "direction": "out",
         "description": "PG&E WEB ONLINE DES:WEB ONLINE ID:{id}", "category": "Utilities",
         "amount": [210, 340]},
        {"key": "water", "schedule": "monthly", "day": 19, "account": "checking", "direction": "out",
         "description": "DUBLIN SAN RAMON SVCS DIST WEB PMT {ref4}", "category": "Utilities",
         "amount": [80, 140]},
        {"key": "bank_fee", "schedule": "monthly", "day": "last", "account": "checking", "direction": "out",
         "description": "MONTHLY SERVICE FEE", "category": "Bank and Card Fees",
         "amount": [30, 30]},
    ],

    "card_payment": {
        "day": 25,
        "checking_description": "CARD SERVICES DES:AUTOPAY ID:{id}",
        "card_description": "AUTOPAY PAYMENT THANK YOU",
        "category": "Credit Card Payment (Transfer)",
    },

    # "group" marks spelling variants of the same vendor. The test checks they
    # all get the same category.
    "everyday": [
        {"key": "ferguson", "weight": 5, "account": "card", "description": "FERGUSON ENT #{ref4}",
         "category": "Materials and Parts", "amount": [250, 2200]},
        {"key": "winsupply", "weight": 2, "account": "card", "description": "WINSUPPLY OF HAYWARD",
         "category": "Materials and Parts", "amount": [150, 1400]},
        {"key": "homedepot", "weight": 2, "account": "card", "description": "THE HOME DEPOT #6612",
         "category": "Materials and Parts", "amount": [40, 600], "group": "Home Depot"},
        {"key": "homedepot_web", "weight": 1, "account": "card", "description": "HOMEDEPOT.COM",
         "category": "Materials and Parts", "amount": [40, 600], "group": "Home Depot"},
        {"key": "homedepot_pro", "weight": 1, "account": "card", "description": "HOME DEPOT PRO 6612",
         "category": "Materials and Parts", "amount": [80, 900], "group": "Home Depot"},
        {"key": "lowes", "weight": 1, "account": "card", "description": "LOWE'S #{ref4}",
         "category": "Materials and Parts", "amount": [30, 350]},
        {"key": "shell", "weight": 4, "account": "card", "description": "SHELL OIL 5744{ref4}",
         "category": "Vehicle and Fuel", "amount": [55, 140]},
        {"key": "chevron", "weight": 3, "account": "card", "description": "CHEVRON {ref4}",
         "category": "Vehicle and Fuel", "amount": [60, 150]},
        {"key": "arco", "weight": 2, "account": "card", "description": "ARCO #{ref4}",
         "category": "Vehicle and Fuel", "amount": [50, 120]},
        {"key": "oreilly", "weight": 1, "account": "card", "description": "OREILLY AUTO {ref4}",
         "category": "Vehicle and Fuel", "amount": [30, 250]},
        {"key": "harbor", "weight": 1, "account": "card", "description": "HARBOR FREIGHT TOOLS {ref3}",
         "category": "Tools and Equipment", "amount": [40, 400]},
        {"key": "toolrepair", "weight": 0.5, "account": "card", "description": "SQ *BAY AREA TOOL REPAIR",
         "category": "Repairs", "amount": [90, 300]},  # made up
        {"key": "staples", "weight": 1, "account": "card", "description": "STAPLES {ref4}{ref3}",
         "category": "Office Supplies", "amount": [20, 140]},
        {"key": "amazon", "weight": 1, "account": "card", "description": "AMZN Mktp US*{id}",
         "category": "Office Supplies", "amount": [15, 90]},
        {"key": "trenchless", "weight": 1, "account": "checking", "description": "ACH PMT TRI-VALLEY TRENCHLESS LLC",
         "category": "Subcontractors", "amount": [1800, 4800]},  # made up
        {"key": "concrete", "weight": 1, "account": "checking", "description": "BILL.COM DES:ROCKRIDGE CONCRETE ID:{id}",
         "category": "Subcontractors", "amount": [900, 3200]},  # made up
        {"key": "permits", "weight": 0.5, "account": "card", "description": "CITY OF {CITY} PERMITS",
         "category": "Licenses and Permits", "amount": [180, 650]},
    ],

    "one_time": [
        {"month": 4, "day": 9, "account": "card", "description": "CA CSLB LICENSE RENEWAL",
         "category": "Licenses and Permits", "amount": 450.00, "note": "Contractor license renewal"},
        {"month": 2, "day": 17, "account": "card", "description": "RIDGID TOOL STORE",
         "category": "Tools and Equipment", "amount": 1689.00, "note": "New drain camera"},
    ],

    # ---------------- Planted problems ----------------

    "personal": [
        {"month": 1, "day": 4, "description": "SPOTIFY USA", "amount": 11.99,
         "note": "Personal music subscription. Easy one."},
        {"month": 2, "day": 22, "description": "COSTCO WHSE #1013 {CITY}", "amount": 243.18,
         "note": "Home groceries. Hard: a contractor could shop at Costco for the business."},
        {"month": 3, "day": 15, "description": "AMZN Mktp US*{id}", "amount": 129.99,
         "note": "A birthday gift. Very hard: Amazon is also used for office supplies, so the statement alone cannot show it."},
    ],

    "unclear_vendor": {
        "month": 4, "day": 18, "account": "card", "description": "TVM SVCS LLC 925",
        "category": "Vehicle and Fuel", "amount": 1386.40,
        "note": "Really a transmission shop that fixed a work van. The name does not say so.",
    },

    "refund": {
        "month": 5, "day": 12, "account": "card", "description": "FERGUSON ENT #4471 CREDIT",
        "category": "Materials and Parts", "amount": 486.20,
        "note": "Returned water heater parts. Reduces Materials and Parts.",
    },

    "duplicates": [
        {"month": 4, "account": "card", "vendor_key": "ferguson"},
        {"month": 6, "account": "card", "vendor_key": "chevron"},
    ],

    # Other planted problems. amount is signed: negative = money out.
    "planted": [
        {"month": 3, "day": 27, "account": "checking", "amount": -1450.00,
         "description": "VENMO DES:PAYMENT INDN:CARLOS MENDOZA ID:{id}",
         "category": "Subcontractors", "problem": "unclear payee", "review": "yes",
         "note": "Paid a helper by Venmo. Could be a subcontractor or personal. Needs a human, and may need a 1099."},  # made up person
        {"month": 5, "day": 20, "account": "checking", "amount": -14800.00,
         "description": "BAY AREA FORD DES:DOWN PMT ID:{id}",
         "category": "Vehicle and Fuel", "problem": "unusually large purchase", "review": "yes",
         "note": "Down payment on a work truck. Large and unusual. A real accountant would likely record it as an asset."},  # made up dealer
    ],

    # Real same-day orders for the same amount that are NOT duplicates.
    "legit_pairs": [
        {"month": 3, "day": 10, "account": "card", "description": "FERGUSON ENT #4471",
         "category": "Materials and Parts", "amount": 485.00,
         "note": "Two identical orders for two different jobs on the same day. Both are real. Flagging is fine as caution."},
    ],
}
