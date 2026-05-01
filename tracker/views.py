from datetime import datetime, timedelta
import logging

from django.utils.timezone import now, make_aware
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponseForbidden
from django.db import transaction as db_transaction
from django.contrib import messages
from django.core.exceptions import ValidationError
from .models import Transaction, Contribution, Subscription, Goals
from .forms import TransactionForm, ContributionForm, SubscriptionForm, GoalForm
from user.models import Team
from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from django.utils.timezone import localtime
from decimal import Decimal
from collections import defaultdict
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce, ExtractMonth, TruncDate


logger = logging.getLogger(__name__)
ZERO = Decimal("0.00")
MONEY_FIELD = DecimalField(max_digits=12, decimal_places=2)


def coalesced_sum(field_name, **kwargs):
    return Coalesce(
        Sum(field_name, **kwargs),
        Value(ZERO, output_field=MONEY_FIELD),
        output_field=MONEY_FIELD,
    )


def signed_total(rows, type_key, amount_key):
    total = ZERO
    for row in rows:
        amount = row[amount_key] or ZERO
        total += amount if row[type_key] == 'add' else -amount
    return total


def totals_by_type(queryset, type_field):
    return queryset.values(type_field).annotate(total=coalesced_sum('amount'))

@login_required
def dashboard(request):
    today = now()

    # Default start and end dates
    default_start_date = today.replace(day=1)
    default_end_date = today

    # Parse start and end dates from GET params
    def parse_date(date_str, default_date):
        try:
            return datetime.strptime(date_str, '%Y-%m-%d')
        except (ValueError, TypeError):
            return default_date

    start_date_str = request.GET.get('start', default_start_date.strftime('%Y-%m-%d'))
    end_date_str = request.GET.get('end', default_end_date.strftime('%Y-%m-%d'))

    start_date = parse_date(start_date_str, default_start_date)
    end_date = parse_date(end_date_str, default_end_date) + timedelta(days=1) - timedelta(seconds=1)

    # Fetch transactions and contributions with optimized queries
    transactions_pure = Transaction.objects.filter(
        user=request.user, 
        team__isnull=True, 
        date__range=[start_date, end_date]
    )

    contributions = Contribution.objects.filter(
        user=request.user, 
        excluded=False, 
        transaction__date__range=[start_date, end_date]
    ).select_related('transaction')

    # Update session only if needed
    if request.session.get('start_date') != start_date_str:
        request.session['start_date'] = start_date_str

    if request.session.get('end_date') != end_date_str:
        request.session['end_date'] = end_date_str

    # Prepare subscription warnings with optimized list comprehension
    subscriptions = Subscription.objects.filter(user=request.user, is_active=True).select_related('user')
    subs_renewal_warning = [
        subscription for subscription in subscriptions 
        if (next_due_date := subscription.get_next_transaction_date()) and 
        make_aware(datetime.combine(next_due_date, datetime.min.time())) <= today
    ]

    # Calculate balance and merge transactions
    current_balance = calculate_balance(transactions_pure, contributions)
    transactions = merge_and_sort_transactions(transactions_pure, contributions)

    # Add pagination to transactions
    page = request.GET.get('page', 1)  # Get the current page number from the request
    paginator = Paginator(transactions, 10)  # 10 transactions per page

    try:
        transactions_page = paginator.page(page)
    except PageNotAnInteger:
        transactions_page = paginator.page(1)  # Deliver the first page if page is not an integer
    except EmptyPage:
        transactions_page = paginator.page(paginator.num_pages)  # Deliver the last page if page is out of range

    # Render the template
    return render(request, 'dashboard.html', {
        'current_balance': current_balance,
        'transactions': transactions_page,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'subs_renewal_warning': subs_renewal_warning,
    })


# Helper Function 1: Calculate Balance
def calculate_balance(transactions_pure, contributions):
    transaction_total = signed_total(
        totals_by_type(transactions_pure, 'transaction_type'),
        'transaction_type',
        'total',
    )
    contribution_total = signed_total(
        totals_by_type(contributions, 'transaction__transaction_type'),
        'transaction__transaction_type',
        'total',
    )
    return transaction_total + contribution_total


# Helper Function 2: Merge and Sort Transactions
def merge_and_sort_transactions(transactions_pure, contributions):
    combined_transactions = list(transactions_pure) + list(contributions)
    return sorted(
        combined_transactions,
        key=lambda x: x.date if isinstance(x, Transaction) else x.transaction.date,
        reverse=True
    )

@login_required
def get_balance_data(request):
    today = now()
    thirty_days_ago = today - timedelta(days=30)

    transactions_by_day = (
        Transaction.objects
        .filter(user=request.user, team__isnull=True, date__gte=thirty_days_ago)
        .annotate(day=TruncDate('date'))
        .values('day', 'transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )
    contributions_by_day = (
        Contribution.objects
        .filter(user=request.user, transaction__date__gte=thirty_days_ago, excluded=False)
        .annotate(day=TruncDate('transaction__date'))
        .values('day', 'transaction__transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )

    daily_totals = defaultdict(lambda: ZERO)
    for row in transactions_by_day:
        daily_totals[row['day']] += row['total'] if row['transaction_type'] == 'add' else -row['total']
    for row in contributions_by_day:
        daily_totals[row['day']] += row['total'] if row['transaction__transaction_type'] == 'add' else -row['total']

    current_balance = ZERO
    balance_data = []

    for i in range(31):
        day = thirty_days_ago + timedelta(days=i)
        day_key = day.date()
        current_balance += daily_totals[day_key]

        balance_data.append({
            'date': day.strftime('%Y-%m-%d'),
            'balance': current_balance
        })

    return JsonResponse(balance_data, safe=False)




@login_required
def add_transaction(request):
    user_language = getattr(request.user, 'language', 'en')  # Default to 'en' if language attribute is missing
    category_choices = Transaction.load_choices('category.json', language=user_language)  # Assuming you're loading categories from a JSON
    
    if request.method == 'POST':
        form = TransactionForm(request.POST, user=request.user)
        if form.is_valid():

            with db_transaction.atomic():  # Ensure atomicity
                # Create the transaction object but don't save it yet
                transaction = form.save(commit=False)
                transaction.user = request.user  # Assign current user as creator
                transaction.save()  # Save transaction first
                transaction_hash = transaction.transaction_hash

                if transaction.team:
                    return redirect('tracker:add_contribution', transaction_hash=transaction_hash)  # Replace with your URL name for success page
                else:
                    # Update goals with the same category
                    goals_with_same_category = list(Goals.objects.filter(user=request.user, category=transaction.category))
                    for goal in goals_with_same_category:
                        goal.current_amount += transaction.amount
                        if goal.current_amount >= goal.target_amount:
                            goal.is_completed = True
                    Goals.objects.bulk_update(goals_with_same_category, ['current_amount', 'is_completed'])

            return redirect('tracker:dashboard')

    else:
        form = TransactionForm(user=request.user)

    teams = Team.objects.filter(users=request.user)  # Assuming teams the user belongs to
    return render(request, 'add_transaction.html', {'form': form, 'teams': teams, 'category_choices': category_choices})

@login_required
def add_contribution(request, transaction_hash):
    transaction = get_object_or_404(
        Transaction.objects.select_related('team'),
        transaction_hash=transaction_hash,
        user=request.user,
    )
    members = list(transaction.team.users.all())
    members_count = len(members)
    amount_per_member = transaction.amount / members_count if members_count > 0 else 0

    if request.method == 'POST':
        try:
            # Wrap the operation in a transaction to ensure atomicity
            with db_transaction.atomic():
                contribution_rows = []
                amounts_by_user_id = {}
                for member in members:
                    # Get the amount for each member and handle the 'paid' checkbox
                    amount = request.POST.get(f'amount_{member.id}')
                    paid = request.POST.get(f'paid_{member.id}') == 'on'

                    if amount is None or amount.strip() == '':
                        continue  # Skip if no amount is provided for the member
                    
                    amount = Decimal(amount)  # Convert the amount to Decimal

                    amounts_by_user_id[member.id] = amount
                    contribution_rows.append(
                        Contribution(
                            transaction=transaction,
                            user=member,
                            amount=amount,
                            paid=paid,
                            excluded=False,
                        )
                    )

                if contribution_rows:
                    Contribution.objects.filter(
                        transaction=transaction,
                        user_id__in=amounts_by_user_id.keys(),
                        excluded=False,
                    ).delete()
                    Contribution.objects.bulk_create(contribution_rows)

                    goals = list(Goals.objects.filter(
                        user_id__in=amounts_by_user_id.keys(),
                        category=transaction.category,
                    ))
                    for goal in goals:
                        goal.current_amount += amounts_by_user_id[goal.user_id]
                        if goal.current_amount >= goal.target_amount:
                            goal.is_completed = True
                    Goals.objects.bulk_update(goals, ['current_amount', 'is_completed'])

            # Redirect to the dashboard after successful processing
            return redirect('tracker:dashboard')

        except Exception:
            # Log the error and show an error message
            logger.exception("Error processing contributions")
            return HttpResponse("There was an error processing the contributions. Please try again.")

    else:
        # Prepare the form for GET requests
        form = ContributionForm()

    # Render the template with the form and context data
    return render(request, 'add_contribution.html', {
        'form': form,
        'members': members,
        'amount_per_member': amount_per_member,
        'transaction': transaction,
    })


@login_required
def get_team_members(request, pk):
    try:
        team = Team.objects.filter(users=request.user).get(pk=pk)
        members = team.users.all()  # Assuming a ManyToMany relationship named 'users'
        members_data = [{"id": member.id, "username": member.username} for member in members]
        
        return JsonResponse({"members": members_data}, status=200)
    except Team.DoesNotExist:
        return JsonResponse({"error": "Team not found."}, status=404)

@login_required
def edit_transaction(request, transaction_hash):
    # Get the transaction object or return a 404 if not found
    transaction = get_object_or_404(Transaction, transaction_hash=transaction_hash, user=request.user)

    # If the form is submitted
    if request.method == "POST":
        form = TransactionForm(request.POST, instance=transaction, user=request.user)
        if form.is_valid():
            transaction = form.save(commit=False)
            transaction.save()
            if transaction.team:
                return redirect('tracker:add_contribution', transaction_hash=transaction_hash)  # Redirect to the dashboard or another page
            else:
                return redirect('tracker:dashboard')
    else:
        # Pre-fill the form with the transaction's current data
        form = TransactionForm(instance=transaction, user=request.user)

    teams = Team.objects.filter(users=request.user)  # Fetch teams the user is part of
    category_choices = Transaction.load_choices('category.json', language=request.user.language)  # Assuming you have category choices in the model

    return render(request, "edit_transaction.html", {
        "form": form,
        "transaction": transaction,
        "teams": teams,
        "category_choices": category_choices,
    })


@login_required
def delete_transaction(request, transaction_hash):
    # Fetch the transaction by transaction_hash
    transaction = get_object_or_404(Transaction, transaction_hash=transaction_hash, user=request.user)

    if request.method == 'POST':
        transaction.delete()
        messages.success(request, "Transaction deleted successfully!")
        return redirect('tracker:dashboard')  # Redirect to dashboard after delete

    return render(request, 'delete_transaction.html', {'transaction': transaction})

@login_required
def exclude_contribution(request, pk):
    contribution = get_object_or_404(Contribution, pk=pk, user=request.user)
    
    if request.method == 'POST':
        # Exclude the contribution and redirect to the dashboard
        contribution.exclude()
        return redirect('tracker:dashboard')
    
    # Render a confirmation page for GET requests
    return render(request, 'exclude_contribution.html', {'contribution': contribution})

@login_required
def goals_progress(request):
    goals = Goals.objects.filter(user=request.user)

    return render(request, 'list_goals.html', context={'goals': goals})

@login_required
def create_goal(request):
    if request.method == "POST":
        form = GoalForm(request.POST, user=request.user)
        if form.is_valid():
            goal = form.save(commit=False)
            goal.user = request.user  # Assign the current logged-in user to the goal
            try:
                goal.save()  # This will trigger the validation in the model's save method
                messages.success(request, 'Goal created successfully!')
                return redirect('tracker:goals_progress')  # Redirect to a goal list or another appropriate page
            except ValidationError as e:
                # If a ValidationError is raised, add it to the form's errors
                form.add_error(None, e.message)
                messages.error(request, e.message)  # Pass the error message to the user
        else:
            messages.error(request, 'There was an error with your form submission. Please try again.')
    else:
        form = GoalForm(user=request.user)

    category_choices = Goals.load_choices('category.json', language=request.user.language) 
    return render(request, 'add_goal.html', {'form': form, "category_choices": category_choices})

@login_required
def edit_goal(request, pk):
    goal = get_object_or_404(Goals, id=pk, user=request.user)
    
    if request.method == "POST":
        form = GoalForm(request.POST, instance=goal, user=request.user)
        if form.is_valid():
            try:
                form.save()
                messages.success(request, 'Goal updated successfully!')
                return redirect('tracker:goals_progress')  # Redirect to a list or detail page
            except ValidationError as e:
                # If a ValidationError is raised, add it to the form's errors
                form.add_error(None, e.message)
                messages.error(request, e.message)  # Pass the error message to the user
        else:
            messages.error(request, 'There was an error with your form submission. Please try again.')
    else:
        form = GoalForm(instance=goal, user=request.user)

    category_choices = Goals.load_choices('category.json', language=request.user.language) 
    return render(request, 'edit_goal.html', {'form': form, 'goal': goal, "category_choices": category_choices})

@login_required
def delete_goal(request, pk):
    goal = get_object_or_404(Goals, id=pk, user=request.user)

    if request.method == 'POST':
        goal.delete()
        messages.success(request, 'Goal deleted successfully.')
        return redirect('tracker:goals_progress')  # Redirect to the goal list after deletion

    return render(request, 'delete_goal.html', {'goal': goal})

@login_required
def get_graph_data(request):
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    

    # Parse the start and end date if provided
    if start_date and end_date:
        start_date = datetime.strptime(start_date, '%Y-%m-%d')
        end_date = datetime.strptime(end_date, '%Y-%m-%d')
        
    else:
        # Default to the last 7 days if no date range is provided
        end_date = now()
        start_date = end_date - timedelta(days=7)

    # Get the selected team IDs from the request
    try:
        selected_team_ids = [int(team_id) for team_id in request.GET.getlist('team_ids')]
    except ValueError:
        return JsonResponse({"error": "Invalid team id."}, status=400)

    teams = list(Team.objects.filter(users=request.user, id__in=selected_team_ids).only('id', 'name'))
    team_totals = {team.id: ZERO for team in teams}

    transaction_rows = (
        Transaction.objects
        .filter(
            user=request.user,
            team__id__in=team_totals.keys(),
            date__range=[start_date, end_date]
        )
        .values('team_id', 'transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )
    contribution_rows = (
        Contribution.objects
        .filter(
            user=request.user,
            excluded=False,
            transaction__date__range=[start_date, end_date],
            transaction__team__id__in=team_totals.keys()
        )
        .values('transaction__team_id', 'transaction__transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )

    for row in transaction_rows:
        team_totals[row['team_id']] += row['total'] if row['transaction_type'] == 'add' else -row['total']
    for row in contribution_rows:
        team_id = row['transaction__team_id']
        team_totals[team_id] += row['total'] if row['transaction__transaction_type'] == 'add' else -row['total']

    total_spent_per_team = [
        {
            'team': team.name,
            'total_spent': team_totals[team.id]
        }
        for team in teams
    ]



    return JsonResponse({
        'total_spent_per_team': total_spent_per_team
    })

@login_required
def create_subscriptions(request):
    category_choices = Subscription.load_choices('category.json', request.user.language)    
    if request.method == 'POST':
        form = SubscriptionForm(request.POST, user=request.user)
        if form.is_valid():
            subscription = form.save(commit=False)
            subscription.user = request.user
            subscription.save()
            return redirect('tracker:user_subscriptions')
    else:
        form = SubscriptionForm(user=request.user)

    subscriptions = Subscription.objects.filter(user=request.user)
    return render(request, 'add_subscription.html', {'form': form, 'subscriptions': subscriptions, 'category_choices': category_choices})

@login_required
def edit_subscription(request, subscription_id):
    # Get the subscription object or raise a 404 if not found
    category_choices = Subscription.load_choices('category.json', request.user.language)
    subscription = get_object_or_404(Subscription, id=subscription_id, user=request.user)

    # If the form is submitted
    if request.method == 'POST':
        form = SubscriptionForm(request.POST, instance=subscription, user=request.user)
        if form.is_valid():
            form.save()
            return redirect('tracker:user_subscriptions')
    else:
        form = SubscriptionForm(instance=subscription, user=request.user)

    return render(request, 'edit_subscription.html', {
        'form': form,
        'subscription': subscription,
        'category_choices': category_choices,
    })

@login_required
def renew_subscription(request, pk):
    subscription = get_object_or_404(Subscription, pk=pk, user=request.user)

    if request.method == 'POST':
        subscription.renew()
        if subscription.category == 'salary':
            Transaction.objects.create(
                user=subscription.user,
                category=subscription.category,
                amount=subscription.amount,
                description=subscription.name,
                transaction_type='add',
                date=subscription.get_next_transaction_date(),
            )
        else:
            Transaction.objects.create(
                user=subscription.user,
                category=subscription.category,
                amount=subscription.amount,
                description=subscription.name,
                transaction_type='expense',
                date=subscription.get_next_transaction_date(),
            )
        return redirect('tracker:dashboard')  # Redirect to the dashboard or another page


@login_required
def cancel_subscription(request, pk):
    subscription = get_object_or_404(Subscription, pk=pk, user=request.user)
    if request.method == 'POST':
        subscription.cancel()
        return redirect('tracker:dashboard')


@login_required
def user_subscriptions(request):
    # Fetch all subscriptions that belong to the logged-in user
    subscriptions = Subscription.objects.filter( user=request.user, is_active=True)
    subscription_totals = {
        row['periodicity']: row['total']
        for row in (
            Subscription.objects
            .filter(~Q(category='salary'), user=request.user, is_active=True)
            .values('periodicity')
            .annotate(total=coalesced_sum('amount'))
        )
    }
    
    # Calculate monthly and annual expected spend
    daily_spend = subscription_totals.get('daily', ZERO) * 30
    weekly_spend = subscription_totals.get('weekly', ZERO) * 4
    monthly_spend = subscription_totals.get('monthly', ZERO)
    annual_spend = subscription_totals.get('annually', ZERO) / Decimal("12")

    # Calculate annual total spend (monthly spend + annual subscriptions)
    weekly_spend += daily_spend
    monthly_spend += weekly_spend
    total_annual_spend = monthly_spend * 12 + annual_spend

    return render(request, 'list_subscriptions.html', {
        'subscriptions': subscriptions,
        'daily_spend': daily_spend,
        'weekly_spend': weekly_spend,
        'monthly_spend': monthly_spend,
        'annual_spend': annual_spend,
        'total_annual_spend': total_annual_spend,
    })


@login_required
def delete_subscription(request, subscription_id):
    subscription = get_object_or_404(Subscription, id=subscription_id, user=request.user)
    
    if request.method == 'POST':
        subscription.delete()
        return redirect('tracker:user_subscriptions')  # Redirect to subscription list or desired page

    return render(request, 'delete_subscription.html', {'subscription': subscription})

@login_required
def export_transactions(request, interval):
    try:
        # Get the start and end dates based on the interval
        if interval == 'current_month':
            start_date = now().replace(day=1)
            end_date = now()
        elif interval == 'current_year':
            start_date = now().replace(month=1, day=1)
            end_date = now()
        elif interval == 'last_year':
            start_date = now().replace(year=now().year - 1, month=1, day=1)
            end_date = now().replace(year=now().year - 1, month=12, day=31)
        elif interval == 'last_month':
            if now().month == 1:
                start_date = now().replace(year=now().year - 1, month=12, day=1)
                end_date = now().replace(year=now().year - 1, month=12, day=31)
            else:
                start_date = now().replace(month=now().month - 1, day=1)
                end_date = now().replace(day=1) - timedelta(days=1)
        elif interval == 'selected':
            start_date_str = request.session.get('start_date')
            end_date_str = request.session.get('end_date')
            if not start_date_str or not end_date_str:
                return HttpResponse("Both start and end dates are required for 'selected' interval.", status=400)
            try:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d') + timedelta(days=1) - timedelta(seconds=1)
            except ValueError:
                return HttpResponse("Invalid date format. Use YYYY-MM-DD.", status=400)
        else:
            return HttpResponse("Invalid interval provided.", status=400)

        # Filter transactions and contributions based on the interval
        transactions = Transaction.objects.filter(
            user=request.user,
            date__gte=start_date,
            date__lte=end_date,
            team__isnull=True
        ).order_by('-date')

        contributions = Contribution.objects.filter(
            user=request.user,
            excluded=False,
            transaction__date__gte=start_date,
            transaction__date__lte=end_date
        ).select_related('transaction').order_by('transaction__date')

        # Combine and sort transactions and contributions
        full_list_transactions = list(transactions) + list(contributions)
        transactions = sorted(
            full_list_transactions,
            key=lambda x: x.date if isinstance(x, Transaction) else x.transaction.date,
            reverse=True
        )

        # Create a workbook and sheet
        wb = Workbook()
        ws = wb.active
        ws.title = "Transactions"

        # Write headers
        headers = ['Description', 'Amount', 'Category', 'Date', 'Transaction Type']
        ws.append(headers)

        # Write data
        for item in transactions:
            # Ensure the date is naive (removing tzinfo if it's timezone-aware)
            date_value = item.date if isinstance(item, Transaction) else item.transaction.date
            if date_value.tzinfo:
                date_value = localtime(date_value).replace(tzinfo=None)

            row = [
                item.description if isinstance(item, Transaction) else item.transaction.description,
                item.amount if isinstance(item, Transaction) else item.transaction.amount,
                item.category if isinstance(item, Transaction) else item.transaction.category,
                date_value.strftime("%d/%m/%Y"),
                item.transaction_type if isinstance(item, Transaction) else item.transaction.transaction_type,
            ]
            ws.append(row)

        # Set column widths for better readability
        for col in range(1, len(headers) + 1):
            col_letter = get_column_letter(col)
            max_length = 0
            for row in ws.iter_rows(min_col=col, max_col=col):
                for cell in row:
                    try:
                        if len(str(cell.value)) > max_length:
                            max_length = len(str(cell.value))
                    except:
                        pass
            ws.column_dimensions[col_letter].width = max_length + 2

        # Create an HTTP response with the Excel file
        response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = f'attachment; filename="transactions_{interval}.xlsx"'

        # Save the workbook to the response
        wb.save(response)
        return response

    except Exception as e:
        return HttpResponse(f"An error occurred: {e}", status=500)


@login_required
def graphs(request):
    current_year = datetime.now().year

    transaction_totals = {
        row['transaction_type']: row['total']
        for row in totals_by_type(
            Transaction.objects.filter(user=request.user, team__isnull=True, date__year=current_year),
            'transaction_type',
        )
    }
    contribution_totals = {
        row['transaction__transaction_type']: row['total']
        for row in totals_by_type(
            Contribution.objects.filter(user=request.user, transaction__date__year=current_year, excluded=False),
            'transaction__transaction_type',
        )
    }

    total_income = transaction_totals.get('add', ZERO) + contribution_totals.get('add', ZERO)
    total_expense = transaction_totals.get('expense', ZERO) + contribution_totals.get('expense', ZERO)

    profit = total_income - total_expense
    profit_ratio = (profit / total_income) * 100 if total_income > 0 else 0

    return render(request, 'graphs.html', {
        'total_income': total_income,
        'total_expense': total_expense,
        'profit': profit,
        'profit_ratio': profit_ratio
    })


@login_required
def get_monthly_balance_data(request):
    current_year = datetime.now().year

    monthly_balance = {month: {'income': ZERO, 'expense': ZERO} for month in range(1, 13)}

    transaction_rows = (
        Transaction.objects
        .filter(user=request.user, team__isnull=True, date__year=current_year)
        .annotate(month=ExtractMonth('date'))
        .values('month', 'transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )
    contribution_rows = (
        Contribution.objects
        .filter(user=request.user, transaction__date__year=current_year, excluded=False)
        .annotate(month=ExtractMonth('transaction__date'))
        .values('month', 'transaction__transaction_type')
        .annotate(total=coalesced_sum('amount'))
    )

    for row in transaction_rows:
        bucket = 'income' if row['transaction_type'] == 'add' else 'expense'
        monthly_balance[row['month']][bucket] += row['total']

    for row in contribution_rows:
        bucket = 'income' if row['transaction__transaction_type'] == 'add' else 'expense'
        monthly_balance[row['month']][bucket] += row['total']

    balance_data = [
        {
            'month': datetime(current_year, month, 1).strftime('%b'),
            'income': monthly_balance[month]['income'],
            'expense': monthly_balance[month]['expense'],
        }
        for month in range(1, 13)
    ]

    return JsonResponse(balance_data, safe=False)


@login_required
def get_expense_per_category(request):

    current_year = datetime.now().year

    category_expenses = defaultdict(lambda: ZERO)

    transaction_rows = (
        Transaction.objects
        .filter(user=request.user, team__isnull=True, date__year=current_year, transaction_type='expense')
        .values('category')
        .annotate(total=coalesced_sum('amount'))
    )
    contribution_rows = (
        Contribution.objects
        .filter(
            user=request.user,
            transaction__date__year=current_year,
            transaction__transaction_type='expense',
            excluded=False,
        )
        .values('transaction__category')
        .annotate(total=coalesced_sum('amount'))
    )

    for row in transaction_rows:
        category_expenses[row['category']] += row['total']
    for row in contribution_rows:
        category_expenses[row['transaction__category']] += row['total']

    expense_data = [
        {
            'category': category,
            'expense': float(amount),
        }
        for category, amount in category_expenses.items()
    ]

    return JsonResponse(expense_data, safe=False)




@login_required
def team_details(request, team_code):
    team = get_object_or_404(Team.objects.prefetch_related('users'), team_code=team_code)
    team_members = list(team.users.all())
    if request.user not in team_members:
        return HttpResponseForbidden("You are not allowed to view this team's details.")

    contributions = (
        Contribution.objects
        .filter(transaction__team=team, excluded=False)
        .select_related('transaction', 'user')
        .order_by('-transaction__date')
    )

    net_relations = defaultdict(Decimal)
    debt_contributions = (
        Contribution.objects
        .filter(
            transaction__team=team,
            excluded=False,
            paid=False,
            transaction__transaction_type='expense',
        )
        .select_related('user')
    )

    for contribution in debt_contributions:
        if contribution.user_id == request.user.id:
            for member in team_members:
                if member.id != request.user.id:
                    net_relations[member] -= contribution.amount
        else:
            net_relations[contribution.user] += contribution.amount

    net_relations = dict(net_relations)  # Convert to a regular dict for template compatibility

    # Pagination to limit the number of contributions displayed
    paginator = Paginator(contributions, 10)  # Show 50 contributions per page
    page_number = request.GET.get('page')
    contributions_page = paginator.get_page(page_number)

    return render(request, 'team_details.html', {
        'team': team,
        'contributions': contributions_page,
        'net_relations': net_relations,
        'team_members': team_members,
    })
