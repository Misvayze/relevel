from collections import Counter
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.db.models import Sum
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Boss, Quest, Skill


class Signup(UserCreationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = "Это имя будет видно в журнале."
        self.fields["password1"].help_text = (
            "От 8 символов. Пароль из одних цифр не подойдёт."
        )
        self.fields["password2"].label = "Повтори пароль"
        self.fields["password2"].help_text = ""


DEMO_SKILLS = {
    "Python": None, "Django": "Python", "Django ORM": "Django",
    "Анализ данных": "Python", "SQL": None,
}
DEMO_QUESTS = [
    ("Написать функцию", "Python", 50, 5),
    ("Разобрать классы", "Python", 50, 3),
    ("Создать проект Django", "Django", 50, 1),
    ("Создать модель квеста", "Django", 50, 0),
    ("Написать запрос с JOIN", "SQL", 75, 0),
    ("Проверить форму входа", "Django", 25, 0),
]


def untouched_demo(user, quests, bosses):
    # В версии 1.2 нет флага демо. Проверяем весь набор, связи и даты.
    if len(quests) != len(DEMO_QUESTS) or len(bosses) != 1:
        return False
    boss = bosses[0]
    if boss.name != "Сессия" or boss.hp != 200:
        return False
    skills = list(user.skill_set.all())
    ids = {s.name: s.pk for s in skills}
    if len(skills) != len(DEMO_SKILLS) or ids.keys() != DEMO_SKILLS.keys():
        return False
    if any(s.parent_id != ids.get(DEMO_SKILLS[s.name]) for s in skills):
        return False
    by_name = {q.name: q for q in quests}
    for name, skill, reward, days in DEMO_QUESTS:
        q = by_name.get(name)
        if not q or q.skill_id != ids[skill] or q.reward != reward:
            return False
        if q.boss_id != (None if skill == "Python" else boss.pk):
            return False
        if bool(days) != bool(q.done):
            return False
        if days and abs(q.done + timedelta(days=days) - user.date_joined) > timedelta(minutes=2):
            return False
    return True


@login_required
@require_POST
@transaction.atomic
def remove_demo(request):
    user = request.user
    quests = list(user.quest_set.all())
    bosses = list(user.boss_set.all())
    if request.POST.get("confirm") != "yes" or not untouched_demo(user, quests, bosses):
        messages.error(request, "Журнал не изменён. Удалить можно только исходный пример.")
        return redirect("/")
    user.quest_set.filter(pk__in=[q.pk for q in quests]).delete()
    user.boss_set.filter(pk=bosses[0].pk).delete()
    # Сначала удаляем дочерние навыки, затем их родителей.
    for name in reversed(DEMO_SKILLS):
        user.skill_set.filter(name=name).delete()
    messages.success(request, "Пример удалён. Журнал пуст.")
    return redirect("/")


@transaction.atomic
def signup(request):
    if request.user.is_authenticated:
        return redirect("/")
    form = Signup(request.POST if request.method == "POST" else None)
    if form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("/")
    return render(
        request, "form.html", dict(form=form, title="Регистрация", signup=True)
    )


def profile(xp):
    return {
        "xp": xp,
        "level": xp // 100 + 1,
        "progress": xp % 100,
        "remaining_xp": 100 - xp % 100,
    }


def skill_tree(user, history):
    points = Counter()
    for quest in history:
        points[quest.skill_id] += quest.reward

    skills = user.skill_set.order_by("pk").in_bulk()
    roots = []
    for skill in skills.values():
        skill.total = points[skill.pk]
        skill.level = skill.total // 100 + 1
        skill.children = []
        skill.remaining = 0
    for skill in skills.values():
        if skill.parent_id:
            parent = skills[skill.parent_id]
            skill.parent_name = parent.name
            parent.children.append(skill)
            skill.remaining = max(0, 100 - parent.total)
        else:
            roots.append(skill)
    return roots


def journal(user, history):
    active = list(
        user.quest_set.filter(done=None).select_related("skill", "boss").order_by("pk")
    )
    bosses = list(user.boss_set.order_by("-pk"))
    damage = Counter()
    completed = Counter()
    pending = Counter(q.boss_id for q in active)
    for quest in history:
        damage[quest.boss_id] += quest.reward
        completed[quest.boss_id] += 1
    for boss in bosses:
        boss.health = max(0, boss.hp - damage[boss.pk])
        boss.completed = completed[boss.pk]
        boss.pending = pending[boss.pk]
        boss.total = boss.completed + boss.pending
    return dict(
        active=active,
        history=history,
        bosses=bosses,
        has_skills=user.skill_set.exists(),
        demo=untouched_demo(user, active + history, bosses),
    )


def statistics(history):
    today = timezone.localdate()
    daily = Counter()
    damage = Counter()
    first = level_up = victory = marathon = None
    xp = 0
    for index, quest in enumerate(reversed(history), start=1):
        day = timezone.localdate(quest.done)
        daily[day] += quest.reward
        xp += quest.reward
        if index == 1:
            first = day
        if xp >= 200 and not level_up:
            level_up = day
        if quest.boss_id:
            damage[quest.boss_id] += quest.reward
            if damage[quest.boss_id] >= quest.boss.hp and not victory:
                victory = day
        if index == 10:
            marathon = day

    week = []
    for i in reversed(range(7)):
        date = today - timedelta(days=i)
        week.append((date, daily[date]))
    badges = [
        ("Первый шаг", "Выполни первый квест", first),
        ("Новая высота", f"{xp} из 200 XP", level_up),
        ("Победитель", "Победи босса", victory),
        ("Марафон", f"{len(history)} из 10 квестов", marathon),
    ]
    return dict(
        week=week,
        weekly=sum(n for _, n in week),
        peak=max(1, max(n for _, n in week)),
        badges=badges,
    )


class FirstQuest(forms.Form):
    task = forms.CharField(
        label="Что хочешь сделать?", max_length=80,
        widget=forms.TextInput(attrs={"placeholder": "Решить пять задач на циклы"}),
    )
    skill = forms.CharField(
        label="Какой навык развиваешь?", max_length=80,
        widget=forms.TextInput(attrs={"placeholder": "Например, Python"}),
    )


@login_required
def home(request):
    user = request.user
    page = request.GET.get("page", "journal")
    history = list(
        user.quest_set.filter(done__isnull=False)
        .select_related("skill", "boss")
        .order_by("-done", "-pk")
    )
    if page == "skills":
        context = {"skills": skill_tree(user, history), "title": "Навыки"}
    elif page == "stats":
        context = {"title": "Прогресс", **statistics(history)}
    else:
        page = "journal"
        context = {"title": "Журнал", **journal(user, history)}
        if not context["has_skills"]:
            form = FirstQuest(request.POST if request.method == "POST" else None)
            if form.is_valid():
                with transaction.atomic():
                    skill = user.skill_set.create(name=form.cleaned_data["skill"])
                    user.quest_set.create(name=form.cleaned_data["task"], skill=skill, reward=50)
                return redirect("/")
            context["first_quest"] = form
        elif request.method == "POST":
            return redirect("/")
    context.update(profile(sum(q.reward for q in history)))
    return render(request, "home.html", dict(context, page=page))


def configure_fields(form, user, kind):
    fields = form.fields
    fields["name"].widget.attrs["placeholder"] = {
        "skill": "Например, Python", "boss": "Например, подготовка к сессии",
        "quest": "Например, решить пять задач на циклы",
    }[kind]
    if "parent" in fields:
        fields["parent"].queryset = user.skill_set.order_by("name")
        fields["parent"].empty_label = "Без предыдущего навыка"
        fields["parent"].help_text = (
            "Набери 100 XP в предыдущем навыке, чтобы открыть новый."
        )
    if "hp" in fields:
        fields["hp"].label = "Запас здоровья"
        fields["hp"].choices = [
            (n, f"{n} HP") for n, label in fields["hp"].choices if n
        ]
        fields["hp"].help_text = "Каждое очко опыта за связанный квест снимает 1 HP."
    if kind == "quest":
        done = user.quest_set.filter(done__isnull=False)
        points = dict(done.values_list("skill_id").annotate(total=Sum("reward")))
        damage = dict(done.values_list("boss_id").annotate(total=Sum("reward")))
        skills = [
            skill.pk
            for skill in user.skill_set.all()
            if not skill.parent_id or points.get(skill.parent_id, 0) >= 100
        ]
        bosses = [
            boss.pk
            for boss in user.boss_set.all()
            if damage.get(boss.pk, 0) < boss.hp or boss.pk == form.instance.boss_id
        ]
        fields["skill"].queryset = user.skill_set.filter(pk__in=skills).order_by("name")
        fields["skill"].empty_label = "Выбери навык"
        fields["boss"].queryset = user.boss_set.filter(pk__in=bosses).order_by("name")
        fields["boss"].empty_label = "Без босса"
        fields["reward"].help_text = "За выполнение ты получишь этот опыт и в профиле, и в выбранном навыке."
        if not bosses:
            fields["boss"].widget = forms.HiddenInput()
        fields["reward"].choices = [
            (n, label) for n, label in fields["reward"].choices if n
        ]
        if len(skills) == 1 and not form.instance.pk:
            form.initial["skill"] = skills[0]


@login_required
def edit(request, kind, pk=None):
    user = request.user
    if (
        kind == "quest"
        and not pk
        and request.method == "GET"
        and not user.skill_set.exists()
    ):
        return redirect("/")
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
        # Родителя выбирают при создании навыка. После первого урона запас HP фиксирован.
        if kind == "skill" or (kind == "boss" and obj.left < obj.hp):
            fields = ["name"]
    form_class = forms.modelform_factory(model, fields=fields)
    initial = {}
    if not pk:
        if kind == "quest":
            initial["reward"] = 50
            for key in ("skill", "boss"):
                if request.GET.get(key, "").isdecimal():
                    initial[key] = request.GET[key]
        elif kind == "boss":
            initial["hp"] = 200
    form = form_class(
        request.POST if request.method == "POST" else None,
        instance=obj,
        initial=initial,
        label_suffix="",
    )
    configure_fields(form, user, kind)
    first_step = kind == "skill" and not pk and request.GET.get("next") == "quest"
    if first_step:
        form.fields.pop("parent", None)
        title = "Первый навык"

    if form.is_valid():
        if pk:
            available.filter(pk=pk).update(**form.cleaned_data)
        else:
            obj = form.save()
            if first_step:
                return redirect(f"/quest/?skill={obj.pk}")
        return redirect(
            {"skill": "/?page=skills", "boss": "/#boss", "quest": "/"}[kind]
        )

    xp = user.quest_set.filter(done__isnull=False).aggregate(
        xp=Sum("reward", default=0)
    )["xp"]
    return render(
        request,
        "form.html",
        dict(
            form=form,
            title=title,
            pk=pk,
            kind=kind,
            first_step=first_step,
            page="skills" if kind == "skill" and not first_step else "journal",
            **profile(xp),
        ),
    )


@login_required
@require_POST
def finish(request, pk):
    quests = request.user.quest_set
    quest = get_object_or_404(quests.select_related("skill", "boss"), pk=pk)
    if not quest.done and not quest.skill.unlocked:
        messages.error(request, "Этот навык ещё закрыт.")
        return redirect("/?page=skills")
    if quest.done or not quests.filter(pk=pk, done=None).update(done=timezone.now()):
        messages.info(request, "Этот квест уже выполнен.")
        return redirect("/")
    message = f"Квест завершён. {quest.skill.name} +{quest.reward} XP."
    xp = quests.filter(done__isnull=False).aggregate(total=Sum("reward"))["total"]
    if xp // 100 > (xp - quest.reward) // 100:
        message += f" Теперь у тебя {profile(xp)['level']}-й уровень."
    if quest.boss_id:
        damage = quests.filter(boss=quest.boss, done__isnull=False).aggregate(
            total=Sum("reward")
        )["total"]
        if damage - quest.reward < quest.boss.hp <= damage:
            message += f" Босс «{quest.boss.name}» побеждён!"

    points = quest.skill.xp
    if points - quest.reward < 100 <= points:
        names = quest.skill.branches.filter(owner=request.user).values_list(
            "name", flat=True
        )
        if names:
            message += " Открыто «" + "», «".join(names) + "»."
    messages.success(request, message)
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
            (
                "У навыка есть квесты или дочерние ветки. Удалить его нельзя."
                if kind == "skill"
                else "С этим боссом связаны квесты. Удалить его нельзя."
            ),
        )
    return redirect("/?page=skills" if kind == "skill" else "/")
