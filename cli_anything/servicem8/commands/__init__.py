from cli_anything.servicem8.commands.auth import auth_group
from cli_anything.servicem8.commands.bookings import bookings_group, staff_group
from cli_anything.servicem8.commands.customers import customers_group
from cli_anything.servicem8.commands.jobs import jobs_group
from cli_anything.servicem8.commands.notes import notes_group
from cli_anything.servicem8.commands.quotes import quotes_group
from cli_anything.servicem8.commands.tasks import tasks_group

ALL_GROUPS = [
    auth_group, jobs_group, customers_group, quotes_group,
    notes_group, tasks_group, bookings_group, staff_group,
]
