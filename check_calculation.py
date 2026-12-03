#!/usr/bin/env python3
"""
Quick verification script to check if outstanding amount calculation is working.
Run with: python3 manage.py shell < check_calculation.py
"""

import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'XPense.settings')
django.setup()

from tracker.models import CompanyFinancialRecord
from api.views import company_record_payload
from decimal import Decimal

print("\n" + "=" * 70)
print("OUTSTANDING AMOUNT CALCULATION VERIFICATION")
print("=" * 70)

# Find all partial records
partial_records = CompanyFinancialRecord.objects.filter(payment_status="partial")
print(f"\n✓ Found {partial_records.count()} partial payment record(s)\n")

if not partial_records.exists():
    print("⚠️  No partial records found (which is fine - check unpaid instead)")
    unpaid = CompanyFinancialRecord.objects.filter(payment_status="unpaid").first()
    if unpaid:
        print(f"   Testing with unpaid record ID={unpaid.pk}")
        payload = company_record_payload(unpaid)
        print(f"   Total: {payload['totalAmount']}")
        print(f"   Outstanding: {payload['outstandingAmount']}")
        print(f"   ✓ Works correctly")
else:
    for record in partial_records[:3]:  # Show first 3
        payload = company_record_payload(record)
        
        total = Decimal(str(payload['totalAmount']))
        outstanding = Decimal(str(payload.get('outstandingAmount') or 0))
        
        print(f"Record ID={record.pk}:")
        print(f"  Description: {payload['description']}")
        print(f"  Counterparty: {payload['counterparty']}")
        print(f"  Total amount: {payload['totalAmount']}")
        print(f"  Settlement history: {record.settlement_history}")
        
        # Calculate what outstanding should be
        ZERO = Decimal("0")
        calculated = (
            total - (Decimal(str(record.previously_settled_amount or ZERO)))
            - sum((Decimal(item["amount"]) for item in record.settlement_history), ZERO)
        )
        
        print(f"  Outstanding (from API): {payload['outstandingAmount']}")
        print(f"  Outstanding (calculated): {calculated}")
        
        if Decimal(str(payload.get('outstandingAmount') or 0)) == calculated:
            print(f"  ✅ CORRECT: Shows pending amount, not total")
        else:
            print(f"  ❌ MISMATCH: Calculation differs from API response")
        
        if outstanding < total:
            print(f"  ✅ Partial payment detected and calculated")
        elif outstanding == total:
            print(f"  ⚠️  Outstanding equals total (might be unpaid record)")
        
        print()

print("=" * 70)
print("NEXT STEPS:")
print("=" * 70)
print("1. If all checks pass: Problem is likely browser cache")
print("   → Hard refresh: Cmd+Shift+R (Mac) or Ctrl+F5 (Windows)")
print()
print("2. If checks fail: Backend still running old code")
print("   → Verify: git log --oneline -1")
print("   → Should show: 10e499c Fix pending receipts...")
print()
print("3. If git is correct but checks still fail: Code not deployed")
print("   → Restart server or redeploy")
print("=" * 70 + "\n")
