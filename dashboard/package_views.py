import json
from decimal import Decimal
from django.db import connection
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView


def _parse_features(raw):
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str):
        s = raw.strip()
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except Exception:
                pass
        return [line.strip() for line in s.split("\n") if line.strip()]
    return []


class AdminPackagesListCreateAPI(APIView):
    """
    Admin CRUD for both:
      - In-House Static Care Packages (is_inhouse_static=True, nutritionist_id=NULL)
      - Individual Expert Nutritionist Packages (is_inhouse_static=False, nutritionist_id=<id>)
    """

    def get(self, request):
        try:
            scope = (request.query_params.get("scope") or "all").strip().lower()
            nutritionist_id = request.query_params.get("nutritionist_id")

            where = ["1=1"]
            params = []
            if scope == "inhouse_static":
                where.append("p.is_inhouse_static = true")
            elif scope == "expert":
                where.append("p.is_inhouse_static = false")
            if nutritionist_id and str(nutritionist_id).isdigit():
                where.append("p.nutritionist_id = %s")
                params.append(int(nutritionist_id))

            where_sql = " AND ".join(where)
            with connection.cursor() as cursor:
                cursor.execute(f"""
                    SELECT
                        p.id, p.nutritionist_id, p.is_inhouse_static, p.title, p.description,
                        p.duration_days, p.price, p.features, p.included_consultations, p.is_active,
                        p.created_at, p.updated_at,
                        COALESCE(u.full_name, '') as nutritionist_name,
                        COALESCE(u.email, '') as nutritionist_email,
                        (SELECT COUNT(*) FROM nutritionist_nutritionistpackagepurchase pp WHERE pp.package_id = p.id AND pp.payment_status = 'PAID') as purchase_count
                    FROM nutritionist_nutritionistpackage p
                    LEFT JOIN user_user u ON p.nutritionist_id = u.id
                    WHERE {where_sql}
                    ORDER BY p.is_inhouse_static DESC, p.is_active DESC, p.price ASC, p.created_at DESC;
                """, params)
                rows = cursor.fetchall()

            results = []
            for r in rows:
                feats = r[7]
                if isinstance(feats, str):
                    try:
                        feats = json.loads(feats)
                    except Exception:
                        feats = []
                results.append({
                    "id": r[0],
                    "nutritionist_id": r[1],
                    "is_inhouse_static": bool(r[2]),
                    "title": r[3],
                    "description": r[4] or "",
                    "duration_days": int(r[5] or 30),
                    "price": float(r[6] or 0),
                    "features": feats if isinstance(feats, list) else [],
                    "included_consultations": int(r[8] or 0),
                    "is_active": bool(r[9]),
                    "created_at": r[10].isoformat() if r[10] else None,
                    "updated_at": r[11].isoformat() if r[11] else None,
                    "nutritionist_name": r[12],
                    "nutritionist_email": r[13],
                    "purchase_count": r[14] or 0,
                })

            return Response({"status": "success", "results": results}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"status": "error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def post(self, request):
        try:
            data = request.data
            is_static = bool(data.get("is_inhouse_static", False))
            nutritionist_id = data.get("nutritionist_id")
            title = str(data.get("title") or "").strip()
            description = str(data.get("description") or "").strip()

            if not title:
                return Response({"status": "error", "message": "Package title is required."}, status=status.HTTP_400_BAD_REQUEST)

            if not is_static and not (nutritionist_id and str(nutritionist_id).isdigit()):
                return Response({"status": "error", "message": "nutritionist_id is required for non-static packages."}, status=status.HTTP_400_BAD_REQUEST)

            price = Decimal(str(data.get("price", 0)))
            duration_days = int(data.get("duration_days", 30))
            included_consultations = max(0, int(data.get("included_consultations", 0) or 0))
            if price < 0:
                return Response({"status": "error", "message": "Price cannot be negative."}, status=status.HTTP_400_BAD_REQUEST)
            if duration_days < 1:
                return Response({"status": "error", "message": "Duration must be at least 1 day."}, status=status.HTTP_400_BAD_REQUEST)

            features = _parse_features(data.get("features"))
            is_active = bool(data.get("is_active", True))
            target_nutri_id = None if is_static else int(nutritionist_id)

            with connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO nutritionist_nutritionistpackage
                        (nutritionist_id, is_inhouse_static, title, description, duration_days, price, features, included_consultations, is_active, created_at, updated_at)
                    VALUES
                        (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, NOW(), NOW())
                    RETURNING id;
                """, [
                    target_nutri_id,
                    is_static,
                    title,
                    description,
                    duration_days,
                    price,
                    json.dumps(features),
                    included_consultations,
                    is_active,
                ])
                new_id = cursor.fetchone()[0]

            return Response({
                "status": "success",
                "id": new_id,
                "message": f"Package '{title}' created successfully.",
            }, status=status.HTTP_201_CREATED)
        except Exception as e:
            return Response({"status": "error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class AdminPackageDetailAPI(APIView):
    def patch(self, request, pk):
        try:
            data = request.data
            updates = []
            params = []

            if "title" in data:
                t = str(data.get("title") or "").strip()
                if not t:
                    return Response({"status": "error", "message": "Title cannot be empty."}, status=status.HTTP_400_BAD_REQUEST)
                updates.append("title = %s")
                params.append(t)
            if "description" in data:
                updates.append("description = %s")
                params.append(str(data.get("description") or "").strip())
            if "price" in data:
                p = Decimal(str(data.get("price")))
                if p < 0:
                    return Response({"status": "error", "message": "Price cannot be negative."}, status=status.HTTP_400_BAD_REQUEST)
                updates.append("price = %s")
                params.append(p)
            if "duration_days" in data:
                d = int(data.get("duration_days"))
                if d < 1:
                    return Response({"status": "error", "message": "Duration must be at least 1 day."}, status=status.HTTP_400_BAD_REQUEST)
                updates.append("duration_days = %s")
                params.append(d)
            if "features" in data:
                updates.append("features = %s::jsonb")
                params.append(json.dumps(_parse_features(data.get("features"))))
            if "included_consultations" in data:
                updates.append("included_consultations = %s")
                params.append(max(0, int(data.get("included_consultations") or 0)))
            if "is_active" in data:
                val = data.get("is_active")
                updates.append("is_active = %s")
                params.append(val in [True, "true", "True", 1, "1"])

            if not updates:
                return Response({"status": "error", "message": "No fields to update."}, status=status.HTTP_400_BAD_REQUEST)

            updates.append("updated_at = NOW()")
            params.append(pk)
            with connection.cursor() as cursor:
                cursor.execute(
                    f"UPDATE nutritionist_nutritionistpackage SET {', '.join(updates)} WHERE id = %s RETURNING id;",
                    params,
                )
                row = cursor.fetchone()
                if not row:
                    return Response({"status": "error", "message": "Package not found."}, status=status.HTTP_404_NOT_FOUND)

            return Response({"status": "success", "id": pk, "message": "Package updated successfully."}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"status": "error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def delete(self, request, pk):
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM nutritionist_nutritionistpackagepurchase WHERE package_id = %s;",
                    [pk],
                )
                cnt = cursor.fetchone()[0] or 0
                if cnt > 0:
                    cursor.execute(
                        "UPDATE nutritionist_nutritionistpackage SET is_active = false, updated_at = NOW() WHERE id = %s RETURNING id;",
                        [pk],
                    )
                    if not cursor.fetchone():
                        return Response({"status": "error", "message": "Package not found."}, status=status.HTTP_404_NOT_FOUND)
                    return Response({
                        "status": "archived",
                        "message": "Package has existing purchases and was deactivated instead of deleted.",
                    })

                cursor.execute("DELETE FROM nutritionist_nutritionistpackage WHERE id = %s RETURNING id;", [pk])
                if not cursor.fetchone():
                    return Response({"status": "error", "message": "Package not found."}, status=status.HTTP_404_NOT_FOUND)

            return Response({"status": "deleted", "message": "Package deleted successfully."})
        except Exception as e:
            return Response({"status": "error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

