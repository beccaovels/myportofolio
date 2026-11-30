from django.db.models import Count
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from main.models import Education, Experience, Skill
from main.permissions import IsPortfolioOwnerOrEditorOrReadOnly, IsPortfolioOwnerOrReadOnly
from main.serializers import EducationSerializer, ExperienceSerializer, SkillSerializer


# Authentication comes from REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]
# (Token first, then Session), so the same views serve the website (session
# cookie + CSRF) and the Flutter app (Authorization: Token <key>).


# --- Auth (Tutorial 10) -----------------------------------------------------

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def api_logout(request):
    """Revoke the caller's token, so it can't be used again.

    Login is DRF's built-in obtain_auth_token (see api_urls.py). request.auth
    is the Token object for token requests and None for session requests.
    """
    if request.auth is not None:
        request.auth.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


# --- Experience (tutorial section) -------------------------------------------

def _experience_queryset():
    # Prefetch stars once so the serializer doesn't query per card.
    return Experience.objects.prefetch_related("starred_by").order_by("-started_at", "id")


@api_view(["GET", "HEAD", "POST"])
@permission_classes([IsPortfolioOwnerOrReadOnly])
def experience_list(request):
    if request.method in ("GET", "HEAD"):
        experiences = _experience_queryset()
        title = request.query_params.get("title", "").strip()
        if title:
            experiences = experiences.filter(title__icontains=title)
        serializer = ExperienceSerializer(
            experiences, many=True, context={"request": request},
        )
        return Response(serializer.data)

    serializer = ExperienceSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "HEAD", "PUT", "PATCH", "DELETE"])
@permission_classes([IsPortfolioOwnerOrReadOnly])
def experience_detail(request, experience_id):
    experience = get_object_or_404(_experience_queryset(), pk=experience_id)

    if request.method in ("GET", "HEAD"):
        serializer = ExperienceSerializer(experience, context={"request": request})
        return Response(serializer.data)

    if request.method == "DELETE":
        experience.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # PUT replaces the whole representation; PATCH keeps omitted fields.
    serializer = ExperienceSerializer(
        experience, data=request.data, partial=request.method == "PATCH",
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def experience_star(request, experience_id):
    experience = get_object_or_404(Experience, pk=experience_id)
    # The starring account always comes from the session, never the body.
    if experience.starred_by.filter(pk=request.user.pk).exists():
        experience.starred_by.remove(request.user)
    else:
        experience.starred_by.add(request.user)
    serializer = ExperienceSerializer(experience, context={"request": request})
    return Response(serializer.data)


# --- Education (Assignment 9, Flutter): owner-only writes --------------------

def _education_queryset():
    # "id" is a tie-breaker so two entries with the same start date keep a
    # stable order between requests.
    return Education.objects.order_by("-started_at", "id")


@api_view(["GET", "HEAD", "POST"])
@permission_classes([IsPortfolioOwnerOrReadOnly])
def education_list(request):
    if request.method in ("GET", "HEAD"):
        serializer = EducationSerializer(_education_queryset(), many=True)
        return Response(serializer.data)

    serializer = EducationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "HEAD", "PUT", "PATCH", "DELETE"])
@permission_classes([IsPortfolioOwnerOrReadOnly])
def education_detail(request, education_id):
    education = get_object_or_404(Education, pk=education_id)

    if request.method in ("GET", "HEAD"):
        return Response(EducationSerializer(education).data)

    if request.method == "DELETE":
        education.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # PUT replaces the whole representation; PATCH keeps omitted fields.
    serializer = EducationSerializer(
        education, data=request.data, partial=request.method == "PATCH",
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


# --- Skills (assignment section): Editors may also update -------------------

def _skill_queryset():
    return Skill.objects.prefetch_related("starred_by").order_by("-created_at", "id")


# Whitelist for ?ordering= on the Skill list. Only these keys are accepted, so
# a client can never order by an arbitrary (or sensitive) column. Every option
# ends with a unique tie-breaker so the order is stable between requests.
SKILL_ORDERINGS = {
    "newest": ("-created_at", "id"),
    "name": (Lower("name").asc(), "-created_at", "id"),
    "stars": ("-star_total", "-created_at", "id"),
}
DEFAULT_SKILL_ORDERING = "newest"


def _order_skills(skills, ordering):
    if ordering not in SKILL_ORDERINGS:
        # DRF turns this into 400 {"ordering": ["..."]}, like a serializer error.
        raise ValidationError({"ordering": [f"Choose one of: {', '.join(SKILL_ORDERINGS)}."]})
    if ordering == "stars":
        skills = skills.annotate(star_total=Count("starred_by", distinct=True))
    return skills.order_by(*SKILL_ORDERINGS[ordering])


@api_view(["GET", "HEAD", "POST"])
@permission_classes([IsPortfolioOwnerOrEditorOrReadOnly])
def skill_list(request):
    if request.method in ("GET", "HEAD"):
        skills = _skill_queryset()
        name = request.query_params.get("name", "").strip()
        if name:
            skills = skills.filter(name__icontains=name)
        ordering = request.query_params.get("ordering", "").strip() or DEFAULT_SKILL_ORDERING
        skills = _order_skills(skills, ordering)
        serializer = SkillSerializer(skills, many=True, context={"request": request})
        return Response(serializer.data)

    serializer = SkillSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "HEAD", "PUT", "PATCH", "DELETE"])
@permission_classes([IsPortfolioOwnerOrEditorOrReadOnly])
def skill_detail(request, skill_id):
    skill = get_object_or_404(_skill_queryset(), pk=skill_id)

    if request.method in ("GET", "HEAD"):
        serializer = SkillSerializer(skill, context={"request": request})
        return Response(serializer.data)

    if request.method == "DELETE":
        skill.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = SkillSerializer(
        skill, data=request.data, partial=request.method == "PATCH",
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def skill_star(request, skill_id):
    skill = get_object_or_404(Skill, pk=skill_id)
    if skill.starred_by.filter(pk=request.user.pk).exists():
        skill.starred_by.remove(request.user)
    else:
        skill.starred_by.add(request.user)
    serializer = SkillSerializer(skill, context={"request": request})
    return Response(serializer.data)
