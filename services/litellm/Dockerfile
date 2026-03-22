FROM docker.litellm.ai/berriai/litellm:main-stable

RUN python3 - <<'PY'
from pathlib import Path

encoding_format_old = '''            if encoding_format is not None:
                optional_params["encoding_format"] = encoding_format
            else:
                # Omiting causes openai sdk to add default value of "float"
                optional_params["encoding_format"] = None
'''
encoding_format_new = '''            if encoding_format is not None:
                optional_params["encoding_format"] = encoding_format
            elif api_base and "dashscope.aliyuncs.com" in api_base:
                # DashScope rejects a JSON null encoding_format even on its OpenAI-compatible endpoint.
                optional_params["encoding_format"] = "float"
'''
dashscope_input_old = '''            api_version = None

            ## EMBEDDING CALL
            response = openai_chat_completions.embedding(
                model=model,
                input=input,
'''
dashscope_input_new = '''            api_version = None

            normalized_input = input
            if api_base and "dashscope.aliyuncs.com" in api_base:
                def _normalize_dashscope_embedding_input(value):
                    try:
                        import tiktoken

                        try:
                            encoding = tiktoken.encoding_for_model(model)
                        except Exception:
                            encoding = tiktoken.get_encoding("cl100k_base")

                        if isinstance(value, list) and all(isinstance(token, int) for token in value):
                            return encoding.decode(value)

                        if isinstance(value, list) and all(isinstance(chunk, list) for chunk in value):
                            decoded_chunks = []
                            for chunk in value:
                                if isinstance(chunk, list) and all(isinstance(token, int) for token in chunk):
                                    decoded_chunks.append(encoding.decode(chunk))
                                else:
                                    return value
                            return decoded_chunks
                    except Exception:
                        return value
                    return value

                # Dify's OpenAI embedding plugin can send token-id arrays that OpenAI accepts
                # but DashScope's compatibility endpoint only accepts text strings.
                normalized_input = _normalize_dashscope_embedding_input(normalized_input)

            ## EMBEDDING CALL
            response = openai_chat_completions.embedding(
                model=model,
                input=normalized_input,
'''
patched_paths = []
for candidate in (
    Path("/app/litellm/main.py"),
    Path("/usr/lib/python3.13/site-packages/litellm/main.py"),
):
    if not candidate.exists():
        continue
    text = candidate.read_text(encoding="utf-8")
    if encoding_format_old not in text and encoding_format_new not in text:
        continue
    updated = text.replace(encoding_format_old, encoding_format_new)
    if dashscope_input_old not in updated and dashscope_input_new not in updated:
        continue
    updated = updated.replace(dashscope_input_old, dashscope_input_new)
    candidate.write_text(updated, encoding="utf-8")
    patched_paths.append(str(candidate))

if not patched_paths:
    raise SystemExit("LiteLLM embedding patch anchor not found in known main.py locations")

print("Patched LiteLLM embedding defaults in %s" % ", ".join(patched_paths))
PY

COPY config.yaml /app/config.yaml

CMD ["--config", "/app/config.yaml", "--port", "4000", "--num_workers", "4"]
