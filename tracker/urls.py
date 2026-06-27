from django.urls import path
from . import views

app_name = 'tracker'

urlpatterns = [

    path('dashboard/', views.dashboard, name='dashboard'),
    path('company/', views.company_dashboard, name='company_dashboard'),
    path('company/setup/', views.company_setup, name='company_setup'),
    path('company/settings/taxes/', views.company_fiscal_settings, name='company_fiscal_settings'),
    path('company/bank-accounts/add/', views.company_add_bank_account, name='company_add_bank_account'),
    path('company/counterparties/add/', views.company_add_counterparty, name='company_add_counterparty'),
    path('company/employees/add/', views.company_add_employee, name='company_add_employee'),
    path('company/vehicles/add/', views.company_add_vehicle, name='company_add_vehicle'),
    path('company/documents/add/', views.company_add_document, name='company_add_document'),
    path('company/records/add/', views.company_add_financial_record, name='company_add_financial_record'),
    path('company/obligations/add/', views.company_add_tax_obligation, name='company_add_tax_obligation'),
    path('company/obligations/<int:pk>/edit/', views.company_edit_tax_obligation, name='company_edit_tax_obligation'),
    path('company/obligations/<int:pk>/delete/', views.company_delete_tax_obligation, name='company_delete_tax_obligation'),
    path('company/obligations/seed/', views.company_seed_obligations, name='company_seed_obligations'),
    path('company/calculators/mileage/', views.company_mileage_calculator, name='company_mileage_calculator'),
    path('company/calculators/payroll/', views.company_payroll_calculator, name='company_payroll_calculator'),
    path('company/scheduled/', views.company_scheduled_transactions, name='company_scheduled_transactions'),
    path('company/export/<int:year>/<int:month>/', views.company_export_monthly, name='company_export_monthly'),
    path('add-transaction/', views.add_transaction, name='add_transaction'),
    path('edit-transaction/<str:transaction_hash>/', views.edit_transaction, name='edit_transaction'),
    path('delete-transaction/<str:transaction_hash>/', views.delete_transaction, name='delete_transaction'),
    path('get-team-members/<int:pk>/', views.get_team_members, name='get_team_members'),
    path('add_contribution/<str:transaction_hash>/', views.add_contribution, name='add_contribution'),
    path('balance_data/', views.get_balance_data, name='balance_data'), 
    path('get-graph-data/', views.get_graph_data, name='get_graph_data'),
    path('create-subscriptions/', views.create_subscriptions, name='create_subscription'),
    path('edit-subscription/<int:subscription_id>/', views.edit_subscription, name='edit_subscription'),
    path('subscriptions/', views.user_subscriptions, name='user_subscriptions'),
    path('subscriptions/delete/<int:subscription_id>/', views.delete_subscription, name='delete_subscription'),
    path('export-transactions/<str:interval>/', views.export_transactions, name='export_transactions'),
    path('renew-subscription/<int:pk>/', views.renew_subscription, name='renew_subscription'),
    path('cancel-subscription/<int:pk>/', views.cancel_subscription, name='cancel_subscription'),
    path('goals-progress/', views.goals_progress, name='goals_progress'),
    path('goals-create/', views.create_goal, name='create_goal'),
    path('goals-edit/<int:pk>/', views.edit_goal, name='edit_goal'),
    path('goals-delete/<int:pk>/', views.delete_goal, name='delete_goal'),
    path('monthly-report/', views.get_monthly_balance_data, name='monthly_report'),
    path('category-report/', views.get_expense_per_category, name='category_report'),
    path('integrated-position/', views.graphs, name='integrated_position'),
    path('exclude-contribution/<int:pk>/', views.exclude_contribution, name='exclude_contribution'),
    path('team-details/<str:team_code>/', views.team_details, name='team_details'),
    path('team-details/<str:team_code>/settle/', views.record_team_settlement, name='record_team_settlement'),
    path(
        'team-details/<str:team_code>/settle/<int:settlement_id>/confirm/',
        views.confirm_team_settlement_receipt,
        name='confirm_team_settlement_receipt',
    ),
    path('notifications/', views.notifications_center, name='notifications_center'),
   

]
