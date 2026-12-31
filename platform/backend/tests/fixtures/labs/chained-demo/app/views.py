def ticket(request, pk):
    return Ticket.objects.get(pk=pk)
