from datetime import timedelta
from django import forms
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import Skill, Boss, Quest


class Signup(UserCreationForm):
    demo = forms.BooleanField(
        label="Добавить пример с квестами и боссом «Сессия»",
        required=False,
        initial=True,
    )


def seed(user):
    python = Skill.objects.create(owner=user, name="Python")
    web = Skill.objects.create(owner=user, name="Django", parent=python)
    Skill.objects.create(owner=user, name="Django ORM", parent=web)
    Skill.objects.create(owner=user, name="Анализ данных", parent=python)
    sql = Skill.objects.create(owner=user, name="SQL")
    boss = Boss.objects.create(owner=user, name="Сессия", hp=200)
    for name, skill, reward, days in [
        ("Написать функцию", python, 50, 5),
        ("Разобрать классы", python, 50, 3),
        ("Создать проект Django", web, 50, 1),
        ("Создать модель квеста", web, 50, 0),
        ("Написать запрос с JOIN", sql, 75, 0),
        ("Проверить форму входа", web, 25, 0),
    ]:
        Quest.objects.create(
            owner=user,
            name=name,
            skill=skill,
            reward=reward,
            boss=None if skill == python else boss,
            done=timezone.now() - timedelta(days=days) if days else None,
        )


@transaction.atomic
def signup(request):
    form = Signup(request.POST if request.method == "POST" else None)
    if form.is_valid():
        user = form.save()
        if form.cleaned_data["demo"]:
            seed(user)
        login(request, user)
        return redirect("/")
    return render(
        request, "form.html", dict(form=form, title="Создать героя", signup=True)
    )


@login_required
def home(request):
    user = request.user
    quests = user.quest_set.select_related("skill", "boss")
    history = list(quests.filter(done__isnull=False).order_by("-done"))
    active = quests.filter(done=None).order_by("pk")
    xp = sum(q.reward for q in history)
    skills = list(user.skill_set.order_by("pk"))
    for skill in skills:
        skill.level, skill.progress = divmod(skill.xp, 100)
        skill.level += 1
    bosses = list(user.boss_set.order_by("-pk"))
    wins = sum(b.left == 0 for b in bosses)
    badges = [
        ("Первый шаг", "Завершить квест", bool(history)),
        ("Новая высота", "Заработать 200 XP", xp >= 200),
        ("Победитель", "Победить босса", wins > 0),
        ("Марафон", "Завершить 10 квестов", len(history) >= 10),
    ]
    week = []
    for i in reversed(range(7)):
        date = timezone.localdate() - timedelta(days=i)
        points = sum(q.reward for q in history if timezone.localdate(q.done) == date)
        week.append((date, points))
    return render(
        request,
        "home.html",
        dict(
            skills=skills,
            page=request.GET.get("page", "journal"),
            bosses=bosses,
            badges=badges,
            peak=max(1, max(n for _, n in week)),
            week=week,
            active=active,
            history=history,
            xp=xp,
            level=xp // 100 + 1,
            progress=xp % 100,
        ),
    )


@login_required
def edit(request, kind, pk=None):
    user = request.user
    model, fields, title = {
        "skill": (Skill, ["name", "parent"], "Новый навык"),
        "boss": (Boss, ["name", "hp"], "Новый босс"),
        "quest": (Quest, ["name", "skill", "reward", "boss"], "Новый квест"),
    }[kind]
    available = model.objects.filter(owner=user)
    if kind == "quest":
        available = available.filter(done=None)
    obj = get_object_or_404(available, pk=pk) if pk else model(owner=user)
    if pk:
        title = {
            "skill": "Изменить навык",
            "boss": "Изменить босса",
            "quest": "Изменить квест",
        }[kind]
        # Keep the tree acyclic and preserve the original target after damage.
        if kind == "skill" or (kind == "boss" and obj.left < obj.hp):
            fields = ["name"]
    form_class = forms.modelform_factory(model, fields=fields)
    form = form_class(request.POST if request.method == "POST" else None, instance=obj)
    if "parent" in fields:
        form.fields["parent"].queryset = user.skill_set.all()
    if kind == "quest":
        form.fields["skill"].queryset = user.skill_set.filter(
            pk__in=[s.pk for s in user.skill_set.all() if s.unlocked]
        )
        form.fields["boss"].queryset = user.boss_set.filter(
            pk__in=[b.pk for b in user.boss_set.all() if b.left or b.pk == obj.boss_id]
        )
    if form.is_valid():
        if pk:
            available.filter(pk=pk).update(**form.cleaned_data)
        else:
            form.save()
        return redirect({"skill": "/?page=skills", "boss": "/#boss", "quest": "/"}[kind])
    return render(
        request,
        "form.html",
        dict(form=form, title=title, pk=pk, kind=kind),
    )


@login_required
@require_POST
def finish(request, pk):
    pending = request.user.quest_set.filter(pk=pk, done=None)
    quest = get_object_or_404(pending)
    if quest.skill.unlocked and pending.update(done=timezone.now()):
        messages.success(request, f"Квест выполнен! +{quest.reward} XP · {quest.skill}")
    return redirect("/")


@login_required
@require_POST
def delete(request, pk, kind="quest"):
    model = {"quest": Quest, "skill": Skill, "boss": Boss}[kind]
    objects = model.objects.filter(owner=request.user, pk=pk)
    if kind == "quest":
        objects = objects.filter(done=None)
    try:
        objects.delete()
    except ProtectedError:
        messages.error(
            request,
            "Запись связана с квестами или другими навыками. Удаление недоступно, чтобы сохранить историю и прогресс.",
        )
    return redirect("/")
