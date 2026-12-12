from decimal import ROUND_FLOOR, Decimal


def balances_for(expenses, members):
    balances = {member: 0 for member in members}
    for expense in expenses:
        amount = Decimal(expense["amount"])
        participants = expense["participants"] or list(members)
        total_paise = int(amount * 100)
        rupees = int(amount.to_integral_value(rounding=ROUND_FLOOR))
        cents = total_paise - rupees * 100

        if cents == 0:
            base, remainder = divmod(rupees, len(participants))
            shares = [base * 100 for _ in participants]
            for index in range(remainder):
                shares[index] += 100
        else:
            base, remainder = divmod(total_paise, len(participants))
            shares = [base for _ in participants]
            for index in range(remainder):
                shares[index] += 1

        balances[expense["payer"]] += total_paise
        for person, share in zip(participants, shares, strict=True):
            balances[person] -= share
    return balances


def settle(expenses, members):
    balances = balances_for(expenses, members)
    debtors = [(-balances[name], name) for name in members if balances[name] < 0]
    creditors = [(balances[name], name) for name in members if balances[name] > 0]
    transfers = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        owed, debtor = debtors[i]
        due, creditor = creditors[j]
        paid = min(owed, due)
        rendered = f"{paid // 100}.{paid % 100:02d}"
        transfers.append({"from": debtor, "to": creditor, "amount": rendered})
        owed -= paid
        due -= paid
        debtors[i] = (owed, debtor)
        creditors[j] = (due, creditor)
        if owed <= 0:
            i += 1
        if due <= 0:
            j += 1
    return transfers
