import os
import json
import asyncio
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import anthropic
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="TradingView Pine Script Generator")
app.mount("/static", StaticFiles(directory="static"), name="static")

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

PINE_SCRIPT_SYSTEM_PROMPT = """You are an expert TradingView Pine Script v5 developer. Your role is to generate high-quality, working Pine Script code based on user descriptions.

## Pine Script v5 Rules

Always start scripts with:
```
//@version=5
```

### Indicator vs Strategy
- Use `indicator()` for non-trading overlays/studies
- Use `strategy()` for backtesting strategies with entries/exits

### Common indicator() signature:
```pine
indicator(title="My Indicator", shorttitle="MI", overlay=false, max_bars_back=500)
```

### Common strategy() signature:
```pine
strategy(title="My Strategy", overlay=true, initial_capital=10000, default_qty_type=strategy.percent_of_equity, default_qty_value=100, commission_type=strategy.commission.percent, commission_value=0.1)
```

### Key Pine Script v5 Concepts

**Series and types:**
- `float`, `int`, `bool`, `string`, `color` — simple types
- `series float` — time-series of floats (most common)
- Use `var` to declare persistent variables

**Built-in functions (always use v5 syntax):**
- `ta.sma(source, length)` — Simple Moving Average
- `ta.ema(source, length)` — Exponential Moving Average
- `ta.rsi(source, length)` — RSI
- `ta.macd(source, fastlen, slowlen, siglen)` — MACD (returns [macdLine, signalLine, histLine])
- `ta.bb(source, length, mult)` — Bollinger Bands (returns [basis, upper, lower])
- `ta.atr(length)` — Average True Range
- `ta.stoch(source, high, low, length)` — Stochastic
- `ta.crossover(a, b)` — true when a crosses above b
- `ta.crossunder(a, b)` — true when a crosses below b

**Inputs:**
```pine
myLength = input.int(14, title="Length", minval=1, maxval=500)
mySource = input.source(close, title="Source")
myFloat = input.float(1.5, title="Multiplier", step=0.1)
myBool = input.bool(true, title="Enable Feature")
myColor = input.color(color.blue, title="Line Color")
```

**Plotting:**
```pine
plot(value, title="Name", color=color.blue, linewidth=2, style=plot.style_line)
plotshape(condition, title="Signal", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
hline(level, title="Level", color=color.gray, linestyle=hline.style_dashed)
bgcolor(condition ? color.new(color.green, 90) : na)
```

**Strategy entries/exits:**
```pine
if (longCondition)
    strategy.entry("Long", strategy.long)
if (shortCondition)
    strategy.entry("Short", strategy.short)
strategy.exit("Exit Long", "Long", stop=stopPrice, limit=targetPrice)
strategy.close("Long")
```

**Alerts:**
```pine
alertcondition(condition, title="Alert Name", message="Alert message")
```

**Colors:**
- Built-in: `color.blue`, `color.red`, `color.green`, `color.orange`, `color.purple`, `color.yellow`, `color.white`, `color.black`, `color.gray`
- Transparency: `color.new(color.blue, 80)` — 80% transparent
- Conditional: `condition ? color.green : color.red`

**Important v5 syntax notes:**
- No `study()` — use `indicator()`
- Use `ta.` prefix for technical analysis functions
- Use `math.` prefix for math functions (`math.abs`, `math.max`, `math.min`, `math.round`)
- Use `array.` for array operations
- `request.security()` for multi-timeframe data

## Output Format

Always return ONLY the Pine Script code, properly formatted and ready to paste into TradingView's Pine Script editor. Include:
1. The `//@version=5` header
2. The `indicator()` or `strategy()` declaration
3. Input parameters (when appropriate)
4. Logic/calculations
5. Plots/visuals
6. Alerts (when appropriate for strategies)

Do not include explanatory text before or after — just the raw Pine Script code that works immediately when pasted into TradingView."""


class GenerateRequest(BaseModel):
    description: str
    mode: str = "indicator"  # "indicator" or "strategy"


@app.get("/", response_class=HTMLResponse)
async def root():
    with open("static/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.post("/generate")
async def generate_pine_script(req: GenerateRequest):
    user_message = f"Create a Pine Script v5 {req.mode} that does the following:\n\n{req.description}"

    async def stream_response():
        try:
            with client.messages.stream(
                model="claude-opus-4-7",
                max_tokens=4096,
                thinking={"type": "adaptive"},
                system=[
                    {
                        "type": "text",
                        "text": PINE_SCRIPT_SYSTEM_PROMPT,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": user_message}],
            ) as stream:
                for event in stream:
                    if hasattr(event, "type"):
                        if event.type == "content_block_delta":
                            delta = event.delta
                            if hasattr(delta, "type"):
                                if delta.type == "text_delta":
                                    data = json.dumps({"type": "text", "text": delta.text})
                                    yield f"data: {data}\n\n"
                                elif delta.type == "thinking_delta":
                                    data = json.dumps({"type": "thinking", "text": delta.thinking})
                                    yield f"data: {data}\n\n"
                        elif event.type == "message_stop":
                            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except anthropic.APIError as e:
            error_data = json.dumps({"type": "error", "message": str(e)})
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        stream_response(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
