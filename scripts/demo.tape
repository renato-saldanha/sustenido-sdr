# Records docs/demo.gif: one real conversation in the chat CLI, with Gemini.
# Run by .github/workflows/demo.yml (VHS on GitHub Actions), never on a local machine:
# it needs GOOGLE_API_KEY, LLM_MODE=gemini and REFERENCE_DATE, which the workflow sets.
# The chat saves the transcript to demo-transcript.md, so the values can be checked
# against the data before the GIF is committed. Fictitious data only (Regra 29).
# To record again on a branch, push a change to this file or to the workflow: GitHub runs the
# workflow by hand only once it is on main, and a run that failed at startup cannot be rerun.

Output docs/demo.gif

Require uv

Set Shell "bash"
Set FontSize 18
Set Width 1280
Set Height 760
Set Padding 24
Set Framerate 24
Set TypingSpeed 45ms

Env LANG "C.UTF-8"
Env LC_ALL "C.UTF-8"

# The start (key check, catalog and manual embeddings) happens off camera; `clear` also
# wipes the typed command, so the recording opens on the chat's welcome lines.
Hide
Type "clear && uv run sustenido-sdr chat --save demo-transcript.md"
Enter
Wait+Line@120s /^Você:\s*$/
Show
Sleep 2s

# 1. Price, PIX and installments, computed in code from products.csv.
Type "Quanto custa o Takamine GD20?"
Sleep 500ms
Enter
Wait+Line@60s /^Você:\s*$/
Sleep 5s

# 2. A follow-up that does not name the product: the history resolves it.
Type "E dá pra parcelar em quantas vezes sem juros?"
Sleep 500ms
Enter
Wait+Line@60s /^Você:\s*$/
Sleep 4s

# 3. An accessory: politely redirected, the store sells instruments only.
Type "Vocês vendem cordas?"
Sleep 500ms
Enter
Wait+Line@60s /^Você:\s*$/
Sleep 4s

# 4. Order status with the order number alone: level 1, no personal data.
Type "Qual o status do pedido 7?"
Sleep 500ms
Enter
Wait+Line@60s /^Você:\s*$/
Sleep 5s

Type "/sair"
Enter
Sleep 2s
