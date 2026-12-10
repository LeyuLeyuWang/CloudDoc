from importlib.resources import files

from pydantic import ValidationError

from ..config import MIME_EXT
from ..errors import Problem
from ..schemas import Invoice

PROMPT = files("cloud_doc").joinpath("prompts/invoice_v1.txt").read_text(encoding="utf-8")


def parse_output(response):
    try:
        if response["stopReason"] != "end_turn":
            raise ValueError
        blocks = response["output"]["message"]["content"]
        if len(blocks) != 1:
            raise ValueError
        text = blocks[0]["text"].strip()
        if len(text.encode()) > 100 * 1024:
            raise ValueError
        lines = text.splitlines()
        if lines and lines[0] in ("```json", "```") and lines[-1] == "```":
            text = "\n".join(lines[1:-1])
        invoice = Invoice.model_validate_json(text)
        if len(invoice.model_dump_json().encode()) > 100 * 1024:
            raise ValueError
        return invoice
    except (KeyError, IndexError, TypeError, ValueError, ValidationError):
        raise Problem(
            "INVALID_MODEL_OUTPUT", "The model returned incomplete or invalid invoice data."
        ) from None


class BedrockExtractor:
    def __init__(self, runtime, model_id):
        self.runtime = runtime
        self.model_id = model_id

    def extract(self, data, mime):
        source = {"format": MIME_EXT[mime], "source": {"bytes": data}}
        attachment = (
            {"document": {**source, "name": "invoice"}}
            if mime == "application/pdf"
            else {"image": source}
        )
        response = self.runtime.converse(
            modelId=self.model_id,
            messages=[{"role": "user", "content": [attachment, {"text": PROMPT}]}],
            inferenceConfig={"temperature": 0, "maxTokens": 2048},
        )
        invoice = parse_output(response)
        usage = response["usage"]
        return invoice, {
            "model_id": self.model_id,
            "input_tokens": usage["inputTokens"],
            "output_tokens": usage["outputTokens"],
            "latency_ms": response["metrics"]["latencyMs"],
        }
