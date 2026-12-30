"""One small function per model provider. Each returns (text, total tokens)."""

import json
import urllib.request


def _post(url, payload, headers):
    request = urllib.request.Request(
        url, json.dumps(payload).encode(), {"Content-Type": "application/json", **headers}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def echo(system, text, max_output):
    """No model. Lets you try the gateway without a cloud account."""
    return f"(echo) {text}", len(text) // 4 + 1


def gemini(project, region, model):
    """Gemini on Google Cloud, using the Cloud Run service account. No API key."""
    host = "aiplatform.googleapis.com" if region == "global" else f"{region}-aiplatform.googleapis.com"
    url = (f"https://{host}/v1/projects/{project}/locations/{region}"
           f"/publishers/google/models/{model}:generateContent")

    def token():
        request = urllib.request.Request(
            "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
            headers={"Metadata-Flavor": "Google"})
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)["access_token"]

    def call(system, text, max_output):
        data = _post(url, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {"maxOutputTokens": max_output},
        }, {"Authorization": f"Bearer {token()}"})
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts), data["usageMetadata"]["totalTokenCount"]
    return call


def azure_openai(endpoint, deployment, key):
    """Azure OpenAI v1 API. Read the key from a secret store, never from the app."""
    def call(system, text, max_output):
        data = _post(f"{endpoint.rstrip('/')}/openai/v1/chat/completions", {
            "model": deployment, "max_completion_tokens": max_output,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
        }, {"api-key": key})
        return data["choices"][0]["message"]["content"] or "", data["usage"]["total_tokens"]
    return call


def bedrock(model_id, region):
    """Amazon Bedrock Converse API, using the IAM role. Needs boto3."""
    import boto3
    client = boto3.client("bedrock-runtime", region_name=region)

    def call(system, text, max_output):
        data = client.converse(
            modelId=model_id, system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": text}]}],
            inferenceConfig={"maxTokens": max_output})
        parts = data["output"]["message"]["content"]
        return "".join(p.get("text", "") for p in parts), data["usage"]["totalTokens"]
    return call
