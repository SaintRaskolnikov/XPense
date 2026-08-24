from django.contrib import admin
from .models import (
    CompanyBankAccount,
    CompanyCounterparty,
    CompanyDocument,
    CompanyEmployee,
    CompanyFinancialRecord,
    CompanyFiscalSettings,
    CompanyMileageExpense,
    CompanyMembership,
    CompanyPayrollCalculation,
    CompanyProfile,
    CompanyTaxObligation,
    CompanyVehicle,
    Contribution,
    Goals,
    PersonalInvestment,
    Transaction,
)

admin.site.register(Transaction)
admin.site.register(Contribution)
admin.site.register(Goals)
admin.site.register(PersonalInvestment)
admin.site.register(CompanyProfile)
admin.site.register(CompanyFiscalSettings)
admin.site.register(CompanyBankAccount)
admin.site.register(CompanyEmployee)
admin.site.register(CompanyVehicle)
admin.site.register(CompanyCounterparty)
admin.site.register(CompanyDocument)
admin.site.register(CompanyFinancialRecord)
admin.site.register(CompanyMileageExpense)
admin.site.register(CompanyMembership)
admin.site.register(CompanyPayrollCalculation)
admin.site.register(CompanyTaxObligation)
# Register your models here.
