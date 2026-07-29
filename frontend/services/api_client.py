import json
import os
from typing import Any
from urllib import error, parse, request

API_BASE_URL = os.getenv("HEALTHOS_API_URL", "http://127.0.0.1:8000")


class ApiClientError(Exception):
    pass


class ApiClient:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or API_BASE_URL).rstrip("/")

    def _request(self, method: str, path: str, *, data: Any = None, headers: dict[str, str] | None = None, timeout: int = 20) -> Any:
        url = f"{self.base_url}{path}"
        headers = headers or {}
        if data is not None and isinstance(data, (dict, list)) and "Content-Type" not in headers:
            data = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = request.Request(url, method=method, data=data, headers=headers)
        try:
            with request.urlopen(req, timeout=timeout) as response:
                body = response.read().decode("utf-8")
                if not body:
                    return {}
                return json.loads(body)
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            raise ApiClientError(f"{exc.code}: {body}") from exc
        except error.URLError as exc:
            raise ApiClientError(str(exc.reason)) from exc

    def get(self, path: str, *, timeout: int = 20) -> Any:
        return self._request("GET", path, timeout=timeout)

    def post(self, path: str, *, data: Any = None, timeout: int = 20) -> Any:
        return self._request("POST", path, data=data, timeout=timeout)

    def put(self, path: str, *, data: Any = None, timeout: int = 20) -> Any:
        return self._request("PUT", path, data=data, timeout=timeout)

    def delete(self, path: str, *, timeout: int = 20) -> Any:
        return self._request("DELETE", path, timeout=timeout)

    def auth_login(self, email: str, password: str) -> Any:
        payload = parse.urlencode({"username": email, "password": password}).encode("utf-8")
        return self._request(
            "POST",
            "/api/v1/auth/login",
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    def auth_me(self) -> Any:
        return self.get("/api/v1/auth/me")

    def list_hospitals(self) -> Any:
        return self.get("/api/v1/hospitals")

    def list_doctors(self) -> Any:
        return self.get("/api/v1/doctors")

    def create_doctor(self, payload: dict[str, Any]) -> Any:
        return self.post("/api/v1/doctors", data=payload)

    def update_doctor(self, doctor_id: str, payload: dict[str, Any]) -> Any:
        return self.put(f"/api/v1/doctors/{doctor_id}", data=payload)

    def delete_doctor(self, doctor_id: str) -> Any:
        return self.delete(f"/api/v1/doctors/{doctor_id}")

    def list_patients(self) -> Any:
        return self.get("/api/v1/patients")

    def create_patient(self, payload: dict[str, Any]) -> Any:
        return self.post("/api/v1/patients", data=payload)

    def update_patient(self, patient_id: str, payload: dict[str, Any]) -> Any:
        return self.put(f"/api/v1/patients/{patient_id}", data=payload)

    def delete_patient(self, patient_id: str) -> Any:
        return self.delete(f"/api/v1/patients/{patient_id}")

    def list_visits(self) -> Any:
        return self.get("/api/v1/visits")

    def create_visit(self, payload: dict[str, Any]) -> Any:
        return self.post("/api/v1/visits", data=payload)

    def update_visit(self, visit_id: str, payload: dict[str, Any]) -> Any:
        return self.put(f"/api/v1/visits/{visit_id}", data=payload)

    def delete_visit(self, visit_id: str) -> Any:
        return self.delete(f"/api/v1/visits/{visit_id}")

    def upload_document(self, *, patient_id: str, uploaded_by_user_id: str, document_type: str, file_bytes: bytes, filename: str, visit_id: str | None = None) -> Any:
        boundary = "----HealthOSBoundary"
        body_parts: list[bytes] = []
        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(f'Content-Disposition: form-data; name="patient_id"\r\n\r\n{patient_id}\r\n'.encode("utf-8"))
        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(f'Content-Disposition: form-data; name="uploaded_by_user_id"\r\n\r\n{uploaded_by_user_id}\r\n'.encode("utf-8"))
        if visit_id:
            body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
            body_parts.append(f'Content-Disposition: form-data; name="visit_id"\r\n\r\n{visit_id}\r\n'.encode("utf-8"))
        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(f'Content-Disposition: form-data; name="document_type"\r\n\r\n{document_type}\r\n'.encode("utf-8"))
        body_parts.append(f"--{boundary}\r\n".encode("utf-8"))
        body_parts.append(
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode("utf-8")
        )
        body_parts.append(file_bytes)
        body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        payload = b"".join(body_parts)
        return self._request(
            "POST",
            "/api/v1/documents/upload",
            data=payload,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            timeout=30,
        )

    def explain_report(self, patient_id: str, report_type: str, document_id: str | None = None) -> Any:
        params = parse.urlencode({"report_type": report_type, "document_id": document_id}) if document_id else parse.urlencode({"report_type": report_type})
        return self.get(f"/api/v1/reports/patients/{patient_id}/explain?{params}")

    def chat_with_patient(self, patient_id: str, user_id: str, question: str) -> Any:
        return self.post(
            f"/api/v1/chat/patients/{patient_id}?user_id={user_id}&question={parse.quote(question)}",
            data={},
        )

    def analyze_xray(self, patient_id: str, document_id: str, file_bytes: bytes, filename: str) -> Any:
        from urllib.request import Request

        boundary = "----HealthOSBoundary"
        body = []
        body.append(f"--{boundary}".encode())
        body.append(f'Content-Disposition: form-data; name="patient_id"\r\n\r\n{patient_id}'.encode())
        body.append(f'Content-Disposition: form-data; name="document_id"\r\n\r\n{document_id}'.encode())
        body.append(f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
        body.append(file_bytes)
        body.append(f"\r\n--{boundary}--\r\n".encode())

        req = Request(
            f"{self.base_url}/api/v1/xray/patients/{patient_id}/analyze",
            data=b"".join(body),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with request.urlopen(req, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
