"""Dia da semana: o hub grava texto com segunda = "0"; o StarChats, numero com domingo = 0."""


def para_starchats(dias):
    return sorted((int(dia) + 1) % 7 for dia in dias or [])


def do_starchats(dias):
    return sorted(str((int(dia) - 1) % 7) for dia in dias or [])
