# Data creep: live plant data in AI context

Plant data arrives without pause. Machines, historians, gateways and people write readings, events and notes every second of every shift, and the volume grows with every new tag, every faster poll and every extra decimal place. AI models read that data through a context window of fixed size, and they write their own output back into the same stream. This page names the problems that appear where those two meet. We call the pattern **data creep**: the steady growth of data around a decision until the data that matters for the decision no longer fits, or no longer stands out.

This page describes problems only. It catalogues what goes wrong so that anyone building or evaluating AI on manufacturing data can recognise each failure when they see it. Each section names one problem, shows how it appears on the floor, and states what it costs.

## The setting

Three things vary at once, and data creep grows from their combination.

- **Model size.** Agents on a FoaMES site range from small local models on an edge box to large hosted models. Smaller models follow long or dense inputs less reliably, and the [equipment complexity levels](Explanation-Equipment-complexity-levels) already tie each class of equipment to a model tier.
- **Context length.** Usable context runs from a few thousand tokens on a small local model to a million tokens or more on a large hosted one. The same question asked of the same plant data therefore lands on readers with capacities that differ by two or three orders of magnitude.
- **Data rate.** A counter that changes once a minute and a vibration channel sampled thousands of times a second sit in the same plant, often on the same machine, and both reach the agent through the same tools.

A worked figure shows the scale. A modest line with 200 tags read once a second produces 5.76 million readings in an eight-hour shift. Written as text, a single reading with its tag, timestamp, value and unit takes roughly ten to twenty tokens. One shift of one line, written out in full, holds roughly 60 to 115 million tokens, many times the largest context windows available today.

## Volume problems

### Information bloat

Raw readings carry far more repetition than information. A temperature that holds steady for an hour repeats the same value thousands of times, each copy with its own timestamp, tag path and unit. Every copy consumes context. The model spends its budget reading confirmation that nothing changed, and the reading that did change sits somewhere in the middle of that repetition.

### Metadata outweighs the value

A reading such as `72.4` travels with a fully qualified tag path, an ISO 8601 timestamp with time zone, a unit, a quality code, a source id and often a JSON envelope. The envelope often holds several times the tokens of the value itself. As sites adopt richer tag naming and richer event formats, the share of context spent on structure rises while the share spent on measurements falls.

### Context overrun

When the data a tool returns exceeds what the model can hold, something gives. Depending on the harness, the request fails, the oldest turns drop out of the conversation, the tool output is cut, or the model receives a silent partial result. Each of these happens at a point the operator never chose, and the boundary moves with every change of model, prompt length or tool output size.

### Truncation at the wrong end

Cuts fall at a fixed position: the head, the tail or the middle of a payload. Plant data has no fixed position for what matters. A stop at 14:02 sits wherever 14:02 lands in the list. A cut that keeps the most recent hour drops the start of the excursion that led to it. A cut that keeps the first rows drops the event that prompted the question. Truncated JSON or CSV can also arrive structurally broken, which a smaller model often fails to notice.

### Attention spread inside a long context

A model that accepts a long context still weighs its parts unevenly. Published evaluations, starting with [Lost in the Middle](https://arxiv.org/abs/2307.03172) (Liu et al., 2023), show recall falling for facts placed in the middle of long inputs. A plant record that technically fits inside the window can still hide the one reading that explains a stop.

### Summarisation loss

Summaries made to save context lose detail by design, and the detail they lose is often the detail an investigation needs. Averages flatten short spikes. Minimum and maximum keep the extremes and drop their timing. A sentence such as "temperature stayed within limits" erases a near miss at the limit. When one model summarises for another, the second model treats the summary as fact and cannot recover what was removed.

### Summaries of summaries

Long-running agents summarise their own history to keep going. Each round compresses the previous round's compression. Errors and omissions from early rounds persist and grow, small numeric slips become settled facts, and the agent's picture of the shift drifts further from the plant's record with every cycle.

### Model output becomes plant data

Agents write as well as read: suggestions, explanations, reports, notes on work orders and annotations on events. That text joins the stream the next agent reads. Verbose models inflate the stream faster than the machines do, and one agent's commentary becomes the next agent's context. Over weeks, the share of the record written by models grows, and a model can end up reasoning over another model's paraphrase of a reading, two steps removed from the instrument.

### Tool fan-out

A single question such as "why did Line 3 lose availability yesterday?" can lead an agent to call several tools: events, counters, downtime, shifts, work orders, measurements. Each tool returns its own slice, often overlapping, often with its own envelope. The combined result regularly runs to many times the size of any one call.

## Sampling and polling problems

### Mixed native rates

Signals on one machine change at very different speeds: a part counter per cycle, a spindle load many times a second, a door switch a few times a shift, a quality result once a batch. Any single collection rate oversamples the slow signals and undersamples the fast ones. When those streams are merged for a model, the slow signals repeat and pad the context, and the fast ones lose shape.

### Aliasing

Sampling a periodic signal slower than twice its frequency produces a false, slower pattern. A vibration, a pressure pulse or a heater cycle read too slowly can look like a gradual drift. A model handed aliased data will explain the false pattern with confidence, because nothing in the data itself shows it is false.

### Polling misses short events

Polling reads the current value on a timer. Anything that starts and ends between two polls never appears: a brief jam, a pressure dip, a short alarm. Micro-stops that dominate real availability losses on high-speed lines are exactly the events most likely to fall between polls. The model then reports a clean interval over a period that held a stop.

### Polling and events disagree

Many sites mix polled values with event-driven ones such as MQTT, OPC UA subscriptions or webhooks. Polled data arrives on a grid. Event data arrives on change. Put side by side, the two disagree about when something happened and how long it lasted. Report-by-exception sources fall silent while nothing changes, and a model reading that silence cannot tell a steady signal from a dead link. FoaMES counts silence as loss in [OEE](Explanation-How-OEE-is-counted) for this reason, but a model reading raw streams has no such rule.

### Bursts after an outage

When a link drops and returns, gateways and edge buffers replay hours of held data in seconds. A context or a tool result sized for steady flow receives a backlog many times larger. Replayed data can also arrive out of order or duplicated, and a model reading it can count the same production twice or see time run backwards.

### Polling load

Agents that poll for fresh data compete with the control and historian systems that need it. Short poll intervals from several agents multiply the load on PLCs, gateways and historian APIs, raise rate-limit errors, and push collectors to drop or delay readings. The data the agent receives then reflects the load it created.

## Precision problems

### False precision

Raw values often carry more digits than the instrument can measure. A thermocouple good to a degree reports `72.41837`. Every extra digit costs tokens across millions of readings, and models tend to repeat the digits they read, presenting noise as resolution in their own reports.

### Rounding drift

Rounding the other way removes real signal. A slow drift of a few hundredths per hour disappears when every value rounds to one decimal place. Rounding at different stages, by the gateway, the historian, the tool and the model, compounds, and two reports of the same reading can disagree in the last digit.

### Floating point and text round trips

Values cross several formats on the way to a model: a PLC register, a binary float, a JSON number, a string in a prompt, and back. `0.1 + 0.2` renders as `0.30000000000000004` in many languages. Large counters lose low digits in 32-bit floats. Scientific notation, thousands separators and decimal commas from different locales reach the model in the same session.

### Models doing arithmetic

Language models read numbers as tokens. Long digit strings split into pieces, and sums, differences and rates computed by the model in text drift from the true result, more so in smaller models and over longer lists. A model asked to total a shift's counts from raw readings can return a plausible, wrong number with no visible error.

## Time and unit problems

### Timestamp drift and mixed clocks

Machines, gateways, historians and servers keep their own clocks. Some drift by seconds a day, some reset on power loss, some run in local time and others in UTC, and daylight saving shifts only some of them. When readings from several sources meet in one context, the order of events can invert. A model reasoning about cause and effect then explains a stop with an event that happened after it.

### Gaps and their meaning

A gap in a series can mean the machine stopped, the link failed, the collector was overloaded, or the value never changed under report-by-exception. The data itself rarely says which. A model filling a gap by assumption, interpolating, carrying the last value forward or treating it as zero, writes a different history each time.

### Unit drift

The same quantity reaches the model in different units: degrees Celsius and Fahrenheit, bar and psi, parts per minute and parts per hour, seconds and milliseconds. Units go missing when data is compacted to save tokens, change when a device is replaced, or sit in a tag name instead of a field. A model that assumes the wrong unit produces an answer off by a fixed factor, and the answer still looks reasonable.

### Counter semantics

Counters reset at shift change, on power loss or by operator action, and wrap at their register limit. Some count up, some count down, some report deltas. A model that reads raw counter values as running totals reports production that never happened or misses production that did. FoaMES computes [counter deltas](Explanation-How-OEE-is-counted) in code for this reason; a model handed raw values has to repeat that reasoning in text, every time.

## Problems that come from varying models

### The same data, different readers

A payload that fits comfortably in a large model's context overruns a small one, and the small model receives a cut or summarised version. Two agents asked the same question about the same shift therefore read different evidence and return different answers. Comparing their output compares their inputs as much as their reasoning.

### Context sized for one model, run on another

Prompts, tool outputs and page sizes tuned for one model carry over when a site changes model, quantisation or provider. A setup that worked with a long context silently degrades on a shorter one, and the failure shows up as quietly worse answers with no error raised.

### Token counts differ between models

Each model family has its own tokenizer. The same JSON payload can differ in token count by tens of percent between models, and numbers, timestamps and tag paths tokenise especially unevenly. A budget measured in characters or rows maps to a different token count for every model on the site.

### Output limits

Models also cap their output. A report, a summary table or a structured result that exceeds the output limit stops mid-structure. Long lists of tags or events written by a model are the outputs most likely to be cut, and a cut list reads as complete unless the reader counts.

### Cost and latency grow with context

Every token read costs time and money on every call. Context that creeps upward raises the cost of each question and slows each answer. On the floor, a slow answer to "why did the line stop?" arrives after the operator has already acted, and the agent's value falls with every second of delay.

## Problems over time

### Creep is gradual

Data creep rarely arrives as one change. A new tag here, a faster poll there, a richer event envelope, a longer agent note, an extra tool in the fan-out. Each change is small and reasonable. Together they move a working setup past a model's limits over weeks, and the first visible symptom is usually an answer that is subtly wrong.

### Retention and recall

Plant questions span very different horizons: the last minute, the last shift, the last campaign, the last year. Long horizons hold the most data and fit worst in context. The comparisons that matter most for improvement, this month against last year, are the ones most exposed to truncation and summarisation loss.

### Provenance fades

Once readings have been resampled, rounded, summarised, merged and paraphrased, the link back to the source reading weakens. A reviewer checking an agent's claim can find it hard to trace a number in a report back to the reading it came from, which matters most in regulated work where every value needs its record.

## Related pages

- [How OEE is counted](Explanation-How-OEE-is-counted): silence as loss, counters as deltas.
- [Agents suggest, people act](Explanation-Agents-suggest-people-act): why agent output stays a suggestion.
- [Equipment complexity levels (ECL)](Explanation-Equipment-complexity-levels): which model tier suits which equipment.
- [Machine event format](Reference-Machine-event-format): the fields every machine event carries.
- [How the benchmark scores agents](Explanation-How-the-benchmark-scores-agents): how agent answers on plant data are graded.
