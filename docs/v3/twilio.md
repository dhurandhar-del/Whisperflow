# Calling through Twilio

MediMantra places two kinds of help call through Twilio when `MM_CALL_PROVIDER=twilio`. Without it, calls stay simulated.

| Call | What happens |
| --- | --- |
| **Web call**: "Call Ravi from this device" on Get help | The browser gets a 10-minute Twilio Access Token and connects with the Twilio Voice JS SDK, using the computer's microphone, with no phone needed. Twilio asks our webhook what to do. We check Twilio's signature, look up the number in **that patient's own** saved contacts, and reply with: say "Connecting you to Ravi", then dial his phone. |
| **Alert call**: the Get help countdown | The worker rings the contact with a spoken message ("Kamala Devi needs help. Please call them now."). Get help shows **Connected** only after Twilio reports the call answered (`in-progress` or `completed`). `busy`, `no-answer` and `failed` show as not connected. |

### "Call Ravi, I'm having a diabetes issue": relay calls

The patient says this in the voice pop-up. MediMantra picks **who**, from the saved contacts, and **what**, the rest of the sentence. It asks *"Shall I call Ravi (son) and tell them: 'I'm having a diabetes issue'?"*, and only calls after **Yes**. Twilio phones Ravi, reads out the message in the patient's language, and listens for his spoken answer. MediMantra stores the answer, classifies it (**on the way**, **getting ready**, **will call**, **can't come**) and shows it on screen: *"Ravi is on the way. Ravi said: 'Haan, main aa raha hoon.'"* An unanswered call shows *"Ravi didn't answer. Try someone else, or call 112."*

Relay calls need only steps 1–5 below, plus `MM_TWILIO_WEBHOOK_BASE`. They don't need the API key or the TwiML App. Twilio sends the answer and the call status to `<base>/v2/webhooks/twilio/relay/<id>/reply` and `…/status`, both signature-checked. Without Twilio, the demo simulates Ravi answering "I'm on my way" and labels it as a demo reply.

### Browser calls

```mermaid
sequenceDiagram
    actor K as Kamala (browser)
    participant API as MediMantra API
    participant T as Twilio
    actor R as Ravi (phone)
    K->>API: POST /v2/help/web-calls {contact_id}
    API-->>K: Access Token (Voice grant, our TwiML App only)
    K->>T: Device.connect({contact_id})
    T->>API: POST /v2/webhooks/twilio/voice (signed)
    API->>API: Verify signature, identity → patient → contact phone
    API-->>T: <Say>Connecting you to Ravi</Say><Dial>+91…</Dial>
    T->>R: Rings Ravi
    R-->>K: Two-way audio
```

## Setup (about 20 minutes)

1. **Create an account** at [twilio.com](https://www.twilio.com/try-twilio) and verify your email and your own mobile number. A trial account includes free credit.
2. **Copy two values from the Console home page** (*Account Info*):
   - 📝 **Account SID** (starts with `AC`)
   - 📝 **Auth Token** (click *Show*)
3. **Get a Twilio phone number:** *Phone Numbers → Manage → Buy a number*. A trial account gets one free. A US number is fine. 📝 Note it in E.164, for example `+14155550123`. This is the caller ID people see.
4. **Allow calls to India:** *Voice → Settings → Geo permissions*. Tick **India**, then **Save**. Without this, calls to `+91` numbers fail with error 13227.
5. **Trial accounts only:** *Phone Numbers → Manage → Verified Caller IDs → Add*, and verify every number the app will call, such as Ravi's (use your own for testing). Trial calls also start with a short Twilio announcement. Upgrading the account removes both limits.
6. **Create an API key** for browser tokens: *Account → API keys & tokens → Create API key*, type **Standard**.
   - 📝 **SID** (starts with `SK`)
   - 📝 **Secret** (shown once, so copy it now)
7. **Create a TwiML App:** *Voice → Manage → TwiML apps → Create new TwiML App*.
   - Friendly name: `MediMantra web calls`
   - **Voice Request URL:** `https://inter.collabup.co.in/v2/webhooks/twilio/voice`, method **HTTP POST**
   - Save, then 📝 copy the app's **SID** (starts with `AP`).
8. **Configure the server.** SSH in, then `sudo nano /opt/medimantra/deploy/ec2/.env` and add:

   ```bash
   MM_CALL_PROVIDER=twilio
   MM_TWILIO_ACCOUNT_SID=AC...
   MM_TWILIO_AUTH_TOKEN=...
   MM_TWILIO_API_KEY_SID=SK...
   MM_TWILIO_API_KEY_SECRET=...
   MM_TWILIO_TWIML_APP_SID=AP...
   MM_TWILIO_CALLER_ID=+1XXXXXXXXXX
   MM_TWILIO_VOICE_URL=https://inter.collabup.co.in/v2/webhooks/twilio/voice
   MM_TWILIO_WEBHOOK_BASE=https://inter.collabup.co.in
   ```

   For relay calls only, you can leave out the API key, secret, TwiML App SID and voice URL.

   `MM_TWILIO_VOICE_URL` must match the TwiML App's Voice Request URL **exactly**, because the signature check uses it. Then pull the code and restart:

   ```bash
   cd /opt/medimantra && git pull origin main && cd deploy/ec2
   sudo docker compose -f docker-compose.prod.yml build api worker
   sudo docker compose -f docker-compose.prod.yml up -d api worker
   ```

## Test

1. Sign in as Kamala. On **Get help**, set the help contact to **your own verified mobile**.
2. Tap **Call … from this device** and allow the microphone. Your phone rings; answer it and talk through the browser. Tap **Hang up**.
3. Tap **Get help** and let the countdown finish. Your phone rings with the alert. Get help shows **Connected** after you answer.

## If something doesn't work

| What you see | Cause | Fix |
| --- | --- | --- |
| No "from this device" button | Settings not loaded | Check `.env` names, then rerun `up -d api worker` |
| Browser says "not available" right away | Missing API key, secret or TwiML App SID | Check the three values in step 8 |
| Call starts, then "Sorry, this call could not be placed" | Signature mismatch | Make `MM_TWILIO_VOICE_URL` identical to the TwiML App URL (https, no trailing slash) |
| Your phone never rings; Twilio logs show error 13227 | India not allowed | Step 4: Geo permissions |
| Error 21219 / "unverified" | Trial account | Step 5: verify the number, or upgrade |
| Alert never shows Connected | Worker not running | `sudo docker compose -f docker-compose.prod.yml logs worker --tail 50` |

The Twilio Console's **Monitor → Logs → Calls** and **Errors** pages show every call and the reason it failed.

## Notes

- **Security:** the browser token can only place calls through our TwiML App, and expires in 10 minutes. The number is chosen on the server, so a tampered browser cannot dial arbitrary numbers. Webhook requests without a valid Twilio signature are refused. Each patient can start 10 web calls per hour (`MM_WEB_CALLS_PER_HOUR`).
- **Caller ID:** Indian phones see the Twilio number (US or other foreign). For real patients, an Indian caller ID needs an India-registered number or an Indian provider.
- **Cost:** each web call is billed for the browser leg plus a call to India. The alert is one call to India. See Twilio's [Voice pricing for India](https://www.twilio.com/en-us/voice/pricing/in).
