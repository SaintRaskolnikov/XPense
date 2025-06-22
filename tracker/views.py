from collections import defaultdict
from datetime import datetime, timedelta
from django.utils.dateparse import parse_date
from decimal import Decimal
import json
import os
import csv
import requests

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from django.db import transaction as db_transaction
from django.db.models import Sum, F, Q
from django.db.models.functions import TruncDay
from django.http import JsonResponse, Http404, HttpResponseForbidden, HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import now, make_aware, is_naive, localtime

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from .models import Transaction, Contribution, Subscription, Goals
from .forms import TransactionForm, ContributionForm, SubscriptionForm, GoalForm
from user.models import Team


@login_required
def dashboard(request):
    today = now()

    # Default start and end dates
    default_start_date = today.replace(day=1)
    default_end_date = today
    user_language = getattr(request.user, 'language', 'en')  # Fallback to 'en'
    category_choices = Transaction.load_choices('category.json', language=user_language)
    category_map = {code: description for code, description in category_choices}
        # Parse start and end dates from GET params
    def parse_date(date_str, default_date):
        try:
            dt = datetime.strptime(date_str, '%Y-%m-%d')
            if is_naive(dt):
                dt = make_aware(dt)
            return dt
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
    for tx in transactions:
        if hasattr(tx, 'transaction'):  # It's a Contribution
            tx.category_label = category_map.get(tx.transaction.category, tx.transaction.category)
        else:  # It's a Transaction
            tx.category_label = category_map.get(tx.category, tx.category)

    # Add pagination to transactions
    page = request.GET.get('page', 1)  # Get the current page number from the request
    paginator = Paginator(transactions, 10)  # 10 transactions per page

    try:
        transactions_page = paginator.page(page)
    except PageNotAnInteger:
        transactions_page = paginator.page(1)  # Deliver the first page if page is not an integer
    except EmptyPage:
        transactions_page = paginator.page(paginator.num_pages)  # Deliver the last page if page is out of range
    print(f'start_date: {start_date}, end_date: {end_date}, current_balance: {current_balance}, transactions_page: {transactions_page}')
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
    balance = 0
    for transaction in transactions_pure:
        if transaction.transaction_type == 'add':
            balance += transaction.amount
        elif transaction.transaction_type == 'expense':
            balance -= transaction.amount

    for contribution in contributions:
        if contribution.transaction.transaction_type == 'add':
            balance += contribution.amount
        elif contribution.transaction.transaction_type == 'expense':
            balance -= contribution.amount

    return balance


# Helper Function 2: Merge and Sort Transactions
def merge_and_sort_transactions(transactions_pure, contributions):
    combined_transactions = list(transactions_pure) + list(contributions)
    return sorted(
        combined_transactions,
        key=lambda x: x.date if isinstance(x, Transaction) else x.transaction.date,
        reverse=True
    )

def get_balance_data(request):
    today = timezone.now().date()

    # Defaults like dashboard view
    default_start_date = today.replace(day=1)
    default_end_date = today

    # Parse start and end dates from GET params or use defaults
    start_str = request.session.get('start_date')
    end_str = request.session.get('end_date')

    start_date = parse_date(start_str) if start_str else default_start_date
    end_date = parse_date(end_str) if end_str else default_end_date

    if start_date is None:
        start_date = default_start_date
    if end_date is None:
        end_date = default_end_date

    # Make aware datetimes for filtering
    start_dt = make_aware(datetime.combine(start_date, datetime.min.time()))
    end_dt = make_aware(datetime.combine(end_date, datetime.max.time()))

    balance_by_day = defaultdict(lambda: Decimal('0'))

    # Transactions grouped by day
    transactions = (
        Transaction.objects
        .filter(user=request.user, team__isnull=True, date__range=(start_dt, end_dt))
        .annotate(day=TruncDay('date'))
        .values('day', 'transaction_type')
        .annotate(total=Sum('amount'))
    )

    for item in transactions:
        day = item['day'].date()
        delta = item['total'] if item['transaction_type'] == 'add' else -item['total']
        balance_by_day[day] += delta

    # Contributions grouped by day
    contributions = (
        Contribution.objects
        .filter(user=request.user, transaction__date__range=(start_dt, end_dt), excluded=False)
        .annotate(
            day=TruncDay('transaction__date'),
            tx_type=F('transaction__transaction_type')
        )
        .values('day', 'tx_type')
        .annotate(total=Sum('amount'))
    )

    for item in contributions:
        day = item['day'].date()
        delta = item['total'] if item['tx_type'] == 'add' else -item['total']
        balance_by_day[day] += delta

    # Prepare daily cumulative balance for each day in range
    balance_data = []
    running_balance = 0
    total_days = (end_date - start_date).days + 1

    for i in range(total_days):
        day_dt = start_date + timedelta(days=i)
        running_balance += balance_by_day.get(day_dt, Decimal('0'))
        balance_data.append({
            'date': day_dt.strftime('%Y-%m-%d'),
            'balance': running_balance
        })

    return JsonResponse(balance_data, safe=False)


@login_required
def add_transaction(request, title = None,cae_designation=None):
    user_language = getattr(request.user, 'language', 'en')  # Default to 'en' if language attribute is missing
    category_choices = Transaction.load_choices('category.json', language=user_language)  # Assuming you're loading categories from a JSON

    
    if request.method == 'POST':
        amount = request.POST.get('amount')
        amount = amount.replace(',', '.')  # Convert comma to period
        amount = float(amount)  # Convert to float after the replacement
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
                    goals_with_same_category = Goals.objects.filter(user=request.user, category=transaction.category)
                    for goal in goals_with_same_category:
                        
                        goal.current_amount += transaction.amount
                        if goal.current_amount >= goal.target_amount:
                            goal.is_completed = True
                        goal.save()

            return redirect('tracker:dashboard')

    else:
        form = TransactionForm(user=request.user)

    teams = Team.objects.filter(users=request.user)  # Assuming teams the user belongs to
    return render(request, 'add_transaction.html', {'form': form, 'teams': teams, 'category_choices': category_choices, 'title': title, 'cae_designation': cae_designation}) 


@login_required
def add_contribution(request, transaction_hash):
    transaction = get_object_or_404(Transaction, transaction_hash=transaction_hash, user=request.user)
    members = transaction.team.users.all()  # Assuming team.users is a related manager
    members_count = members.count()
    amount_per_member = transaction.amount / members_count if members_count > 0 else 0

    if request.method == 'POST':
        try:
            # Wrap the operation in a transaction to ensure atomicity
            with db_transaction.atomic():
                for member in members:
                    # Get the amount for each member and handle the 'paid' checkbox
                    amount = request.POST.get(f'amount_{member.id}')
                    paid = request.POST.get(f'paid_{member.id}') == 'on'

                    if amount is None or amount.strip() == '':
                        continue  # Skip if no amount is provided for the member
                    
                    amount = Decimal(amount)  # Convert the amount to Decimal
                    
                    # Check for an existing contribution and delete it
                    existing_contribution = Contribution.objects.filter(
                        transaction=transaction, user=member, excluded=False
                    ).first()
                    if existing_contribution:
                        existing_contribution.delete()
                    
                    # Create a new contribution
                    Contribution.objects.create(
                        transaction=transaction,
                        user=member,
                        amount=amount,
                        paid=paid,
                        excluded=False
                    )

                    # Update goals with the same category for this member
                    goals_with_same_category = Goals.objects.filter(user=member, category=transaction.category)
                    for goal in goals_with_same_category:
                        goal.current_amount += amount
                        if goal.current_amount >= goal.target_amount:
                            goal.is_completed = True
                        goal.save()

            # Redirect to the dashboard after successful processing
            return redirect('tracker:dashboard')

        except Exception as e:
            # Log the error and show an error message
            print(f"Error processing contributions: {e}")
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
        team = Team.objects.get(pk=pk)
        members = team.users.all()  # Assuming a ManyToMany relationship named 'users'
        members_data = [{"id": member.id, "username": member.username} for member in members]
        
        return JsonResponse({"members": members_data}, status=200)
    except Team.DoesNotExist:
        return JsonResponse({"error": "Team not found."}, status=404)

@login_required
def edit_transaction(request, transaction_hash):
    # Get the transaction object or return a 404 if not found
    transaction = get_object_or_404(Transaction, transaction_hash=transaction_hash)

    # Check if the current user is allowed to edit this transaction
    if transaction.user != request.user:
        return HttpResponseForbidden("You are not allowed to edit this transaction.")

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

def exclude_contribution(request, pk):
    contribution = get_object_or_404(Contribution, pk=pk)
    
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

def delete_goal(request, pk):
    goal = get_object_or_404(Goals, id=pk)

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
    selected_team_ids = request.GET.getlist('team_ids')
    selected_team_ids = [int(team_id) for team_id in selected_team_ids]
    

    # Filter transactions and contributions based on the selected date range and teams
    transactions_pure = Transaction.objects.filter(
        user=request.user,
        team__id__in=selected_team_ids,
        date__range=[start_date, end_date]
    ).order_by('date')

   

    contributions = Contribution.objects.filter(
        user=request.user,
        excluded=False,
        transaction__date__range=[start_date, end_date],
        transaction__team__id__in=selected_team_ids
    ).order_by('transaction__date')


    # Initialize team totals (remove category handling)
    team_totals = {team.id: 0 for team in Team.objects.filter(id__in=selected_team_ids)}

    # Loop through transactions and contributions to accumulate the total spent per team
    for transaction in transactions_pure:
        if transaction.transaction_type == 'add':
            team_totals[transaction.team.id] += transaction.amount
        elif transaction.transaction_type == 'expense':
            team_totals[transaction.team.id] -= transaction.amount

    for contribution in contributions:
        if contribution.transaction.transaction_type == 'add':
            team_totals[contribution.transaction.team.id] += contribution.amount
        elif contribution.transaction.transaction_type == 'expense':
            team_totals[contribution.transaction.team.id] -= contribution.amount

    # Prepare the final data for the response
    total_spent_per_team = [
        {
            'team': Team.objects.get(id=team_id).name,  # Assuming you want the team name
            'total_spent': team_totals[team_id]
        }
        for team_id in selected_team_ids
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
    subscription = get_object_or_404(Subscription, id=subscription_id)
    
    # Check if the subscription belongs to the current user
    if subscription.user != request.user:
        raise Http404("You are not authorized to edit this subscription.")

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
    subscription = get_object_or_404(Subscription, pk=pk)
    if subscription.user != request.user:
        raise Http404("You are not authorized to renew this subscription.")
    else:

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
    subscription = get_object_or_404(Subscription, pk=pk)
    if subscription.user != request.user:
        raise Http404("You are not authorized to cancel this subscription.")
    else:
        if request.method == 'POST':
            subscription.cancel()
            return redirect('tracker:dashboard')


@login_required
def user_subscriptions(request):
    # Fetch all subscriptions that belong to the logged-in user
    subscriptions = Subscription.objects.filter( user=request.user, is_active=True)
    subscription_list = Subscription.objects.filter(~Q(category='salary'), user=request.user, is_active=True)
    
    # Calculate monthly and annual expected spend
    daily_spend = 0
    weekly_spend = 0 + daily_spend
    monthly_spend = 0 + weekly_spend
    annual_spend = 0

    for subscription in subscription_list:
        if subscription.periodicity == 'daily':
            daily_spend += subscription.amount * 30
        elif subscription.periodicity == 'weekly':
            weekly_spend += subscription.amount * 4

        elif subscription.periodicity == 'monthly':
            monthly_spend += subscription.amount
        elif subscription.periodicity == 'annual':
            annual_spend += subscription.amount / 12  # Divide by 12 to get monthly equivalent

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
    subscription = get_object_or_404(Subscription, id=subscription_id)
    
    if request.method == 'POST':
        subscription.delete()
        return redirect('tracker:user_subscriptions')  # Redirect to subscription list or desired page

    return render(request, 'delete_subscription.html', {'subscription': subscription})

@login_required
def delete_transaction(request, transaction_hash):
    transaction = get_object_or_404(Transaction, transaction_hash=transaction_hash)
    
    if request.method == 'POST':
        transaction.delete()
        return redirect('tracker:dashboard')  # Redirect to subscription list or desired page

    return render(request, 'delete_transaction.html', {'transaction': transaction})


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
        ).order_by('transaction__date')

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

    # Fetch transactions and contributions for the user with the date filter
    transactions_pure = Transaction.objects.filter(user=request.user, team__isnull=True, date__year=current_year)
    contributions = Contribution.objects.filter(user=request.user, transaction__date__year=current_year, excluded=False)

    # Calculate totals
    total_income = sum(transaction.amount for transaction in transactions_pure if transaction.transaction_type == 'add')
    total_expense = sum(transaction.amount for transaction in transactions_pure if transaction.transaction_type == 'expense')
    total_income += sum(contribution.amount for contribution in contributions if contribution.transaction.transaction_type == 'add')
    total_expense += sum(contribution.amount for contribution in contributions if contribution.transaction.transaction_type == 'expense')

    profit = round(total_income - total_expense, 1)
    profit_ratio = round((profit / total_income) * 100, 1) if total_income > 0 else 0

    return render(request, 'graphs.html', {
        'total_income': round(total_income, 1),
        'total_expense': round(total_expense, 1),
        'profit': profit,
        'profit_ratio': profit_ratio
    })


@login_required
def get_monthly_balance_data(request):
    current_year = datetime.now().year
    # Fetch transactions and contributions
    transactions_pure = Transaction.objects.filter(user=request.user, team__isnull=True, date__year=current_year)
    contributions = Contribution.objects.filter(user=request.user, transaction__date__year=current_year, excluded=False)

    monthly_balance = {month: {'income': 0, 'expense': 0} for month in range(1, 13)}

    for transaction in transactions_pure:
        month = transaction.date.month
        if transaction.transaction_type == 'add':
            monthly_balance[month]['income'] += transaction.amount
        elif transaction.transaction_type == 'expense':
            monthly_balance[month]['expense'] += transaction.amount

    for contribution in contributions:
        month = contribution.transaction.date.month
        if contribution.transaction.transaction_type == 'add':
            monthly_balance[month]['income'] += contribution.amount
        elif contribution.transaction.transaction_type == 'expense':
            monthly_balance[month]['expense'] += contribution.amount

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
    
    user_language = getattr(request.user, 'language', 'en')  # fallback language
    category_choices = Transaction.load_choices('category.json', language=user_language)
    
    # Build a dict mapping codes to descriptions from loaded choices
    category_map = {code: description for code, description in category_choices}


    transactions_pure = Transaction.objects.filter(
        user=request.user,
        team__isnull=True,
        date__year=current_year,
        transaction_type='expense'
    )
    contributions = Contribution.objects.filter(
        user=request.user,
        transaction__date__year=current_year,
        transaction__transaction_type='expense',
        excluded=False
    )

    category_expenses = {}

    for transaction in transactions_pure:
        code = transaction.category
        description = category_map.get(code, code)  # fallback to code if missing
        category_expenses[description] = category_expenses.get(description, 0) + transaction.amount

    for contribution in contributions:
        code = contribution.transaction.category
        description = category_map.get(code, code)
        category_expenses[description] = category_expenses.get(description, 0) + contribution.amount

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
    team = get_object_or_404(Team, team_code=team_code)
    team_members = list(team.users.all())
    if request.user not in team_members:
        return HttpResponseForbidden("You are not allowed to view this team's details.")
    contributions = (
        Contribution.objects
        .filter(transaction__team=team, excluded=False)
        .select_related('transaction', 'user')
        .order_by('-transaction__date')
    )

    individual_owes = defaultdict(lambda: defaultdict(Decimal))  
    net_relations = defaultdict(Decimal)

    for contribution in contributions:
        user = contribution.user
        transaction = contribution.transaction

        if not contribution.paid and transaction.transaction_type == 'expense':
            for member in team_members:
                if member != user:
                    individual_owes[user][member] += contribution.amount

    logged_in_user = request.user
    for debtor, creditors in individual_owes.items():
        for creditor, amount in creditors.items():
            if logged_in_user == debtor:
                net_relations[creditor] -= amount
            elif logged_in_user == creditor:
                net_relations[debtor] += amount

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

@login_required
def qr_scan(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            qr_data = data.get('qr_data')
            if not qr_data:
                return JsonResponse({'error': 'No QR data provided'}, status=400)

            # Process the QR code to extract relevant information
            result = process_qr_code(qr_data)
            if not result:
                return JsonResponse({'error': 'Failed to process QR code'}, status=400)

            # Extract information from the processed result
            title = result.get('title')
            category = result.get('category')
            amount = result.get('amount')

            # Create and save the new transaction
            transaction = Transaction.objects.create(
                user=request.user,
                description=title,
                amount=amount,
                category=category,
                transaction_type='expense'
            )

            # Return JSON with the redirect URL
            return JsonResponse({
                'redirect_url': reverse('tracker:edit_transaction', args=[transaction.transaction_hash])
            })

        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON'}, status=400)
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)

    return render(request, 'qr_scan.html')
    
def parse_qr_code_data(qr_text):
    segments = qr_text.split('*')
    data = {}
    for segment in segments:
        if ':' in segment:
            key, value = segment.split(':', 1)
            data[key] = value
    return data

def get_cae_designation(cae_code):
    if not cae_code:
        print ("CAE code is None")
        return None
    else:

        file_path = os.path.join(settings.BASE_DIR, "choices", "cae.csv")
        with open(file_path, mode='r', encoding='utf-8') as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                if row.get("CAE") == cae_code:
                    print(row.get("Designação"))
                    return row.get("Designação", "").strip()[:99]
                

def get_company_info(nif):
    api_key = "e67a2b8a3810f5fda9a50506edf7e62d"
    url = f"http://www.nif.pt/?json=1&q={nif}&key={api_key}"
    print(f"Fetching company info for NIF {nif} from {url}")
    
    try:
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()
        print(f"Response data: {data}")

        if data.get("result") != "success":
            print(f"API error: {data.get('message')}")
            return None

        record = data.get("records", {}).get(str(nif))
        if not record:
            print(f"No record found for NIF {nif}")
            return None

        title = record.get("title", "").strip()[:99]
        cae_code = record.get("cae")
        activity = record.get("activity", "").strip()[:99] or record.get("category", "").strip()[:99]

        # Determine fallback using CAE code if activity/category is not available
        if not activity and cae_code:
            if isinstance(cae_code, list):
                cae_code = max(map(int, cae_code))
            elif isinstance(cae_code, str) and ',' in cae_code:
                cae_code = max(map(int, cae_code.split(',')))
            else:
                cae_code = int(cae_code)

            cae_designation = get_cae_designation(str(cae_code)) or "Unknown Activity"
            activity = cae_designation

        return {
            "title": activity or title or f"NIF {nif}",
            "cae": cae_code,
            "category": activity or "Unknown"
        }

    except requests.RequestException as e:
        print(f"Network/API error while fetching company info: {e}")
    except ValueError as e:
        print(f"JSON decoding error: {e}")
    except Exception as e:
        print(f"Unexpected error: {e}")

    return None



def process_qr_code(qr_text):
    data = parse_qr_code_data(qr_text)
    if data.get("C") == "PT":
        nif = data.get("A")
        amount = data.get("O")
        if nif:
            company_info = get_company_info(nif)
            if company_info:
                return {
                    "title": company_info.get("title"),
                    "category": company_info.get("category") or "Unknown",
                    "amount": amount
                }
            else:
                return {
                    "title": nif,
                    "category": "Unknown",
                    "amount": amount
                }
    return None

