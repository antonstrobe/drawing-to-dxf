"""Получение фиксированной локальной модели через официальный реестр Ollama."""
import json

import httpx

MODEL = "gemma4:e2b"
MODEL_PAGE = f"https://ollama.com/library/{MODEL}"
REGISTRY_MODEL = f"registry.ollama.ai/library/{MODEL}"
URL = "http://127.0.0.1:11434"


def installed():
    with httpx.Client(base_url=URL, trust_env=False, timeout=8) as client:
        response = client.post("/api/show", json={"model": MODEL})
        if response.status_code == 404:
            return False
        response.raise_for_status()
        meta = response.json()
        if "vision" not in meta.get("capabilities", []) or meta.get("remote_model") or meta.get("remote_host"):
            raise ValueError("Установленный тег не указывает на локальную модель с vision.")
        return True


def pull():
    timeout = httpx.Timeout(180, connect=5)
    with httpx.Client(base_url=URL, trust_env=False, timeout=timeout) as client:
        with client.stream("POST", "/api/pull", json={"model": REGISTRY_MODEL, "stream": True}) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise ValueError("Ollama прервала загрузку: " + str(event["error"])[:240])
                status = event.get("status", "")
                if status == "success":
                    break
                total = event.get("total", 0)
                done = event.get("completed", 0)
                if total:
                    yield min(1.0, done/total), f"Загрузка слоя: {done/1e6:.0f} из {total/1e6:.0f} МБ"
                elif "verifying" in status:
                    yield 1.0, "Проверка контрольной суммы"
                else:
                    yield 0.0, "Получение данных из официального реестра Ollama"
            else:
                raise ValueError("Соединение прервалось до завершения загрузки.")
    if not installed():
        raise ValueError("После загрузки Ollama не видит локальную модель.")


def setup_panel(st):
    state = st.session_state
    if "model_setup" not in state:
        state.model_setup = "check"
    if state.model_setup in {"check", "pull"}:
        try:
            if state.model_setup == "pull" or not installed():
                bar = st.progress(0, text="Загрузка Gemma 4 E2B из официального реестра Ollama")
                for fraction, message in pull():
                    bar.progress(fraction, text=message)
                bar.empty()
            state.model_setup = "ready"
        except (httpx.HTTPError, ValueError) as error:
            state.model_setup = "error"
            state.model_error = str(error) if isinstance(error, ValueError) else (
                "Проверьте доступность локальной Ollama и подключение для загрузки модели."
            )
    ready = state.model_setup == "ready"
    title = "✓ Gemma 4 E2B установлена" if ready else "Gemma 4 E2B требует подготовки"
    with st.expander(title, expanded=not ready):
        st.link_button("Официальная страница модели", MODEL_PAGE)
        if not ready:
            st.text(state.model_error)
        if st.button("Проверить обновление Gemma" if ready else "Повторить загрузку Gemma"):
            state.model_setup = "pull" if ready else "check"
            st.rerun()

