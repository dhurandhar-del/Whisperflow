# Calling through Amazon Connect

> **Note:** AWS accounts registered in India (AISPL) cannot create Amazon Connect instances. Use [Twilio](twilio.md) instead. This adapter remains for accounts under Amazon Web Services Inc.

MediMantra places two kinds of call through Amazon Connect. Until Connect is configured, both stay simulated.

| Call | Who starts it | What happens |
| --- | --- | --- |
| **Web call**: "Call Ravi from this device" on Get help | The patient, in the browser, with no phone | The browser starts a Connect contact with `StartWebRTCContact` and joins its audio with the Chime SDK. The **web call flow** says who it is calling, then transfers to the help contact's phone. The patient and the contact talk through the browser. |
| **Alert call**: the Get help countdown | The worker, after the cancel window | `StartOutboundVoiceContact` rings the help contact. The **alert flow** plays "*Kamala Devi* needs help. Please call her now." Get help shows "Connected" only when Connect reports that the callee answered. |

The phone number always comes from the patient's saved help contacts on the server. The browser only says which contact to call. Calls are idempotent (`ClientToken`), so a retried request never rings twice.

```mermaid
sequenceDiagram
    actor K as Kamala (browser)
    participant API as MediMantra API
    participant C as Amazon Connect
    actor R as Ravi (phone)
    K->>API: POST /v2/help/web-calls {contact_id}
    API->>C: StartWebRTCContact(flow=web, Attributes.destination=+91…)
    C-->>API: ContactId + meeting/attendee join data
    API-->>K: join data
    K->>C: Join audio (Chime SDK, microphone)
    C->>R: Flow: "Connecting you to Ravi" → Transfer to phone number
    R-->>K: Two-way audio
    K->>API: Hang up → POST /v2/help/web-calls/{id}/end → StopContact
```

## 1. Create the instance

1. In the AWS console, open **Amazon Connect** in a Region that has it. Mumbai (`ap-south-1`) is not on AWS's [Region list](https://docs.aws.amazon.com/connect/latest/adminguide/regions.html) at the time of writing. **Asia Pacific (Singapore) `ap-southeast-1`** is the closest.
2. **Create instance**. Use Connect-managed identity, allow **outbound calls**, and turn off inbound if you don't need it. Note the **instance ID** (the last part of the instance ARN).
3. In the instance's **Channels → Telephony** settings, **claim a phone number** for outbound caller ID. This becomes `MM_CONNECT_SOURCE_NUMBER`.
4. Under **Outbound caller ID**, assign that number to the queue the flows use, or to `BasicQueue`.

> **Calling Indian phones.** A Connect number in Singapore or the US shows a foreign caller ID in India. AWS does not offer an Indian caller ID through Connect self-service. Some phones and carriers flag such calls as spam. Test with your own phone first. For real patients, consider an India-based provider (Exotel or Plivo). The adapter in `providers/connect.py` is the place to add one.

## 2. Create the two flows

Open **Routing → Flows → Create flow**. Both are of the **Inbound flow** type: the API runs inbound-type flows even for outbound calls.

**MediMantra web call** (`MM_CONNECT_WEB_FLOW_ID`):

1. **Set voice**: Language *English (India)*, Voice *Kajal* (neural).
2. **Set logging behavior**: optional.
3. **Play prompt**: text-to-speech, *Set dynamically*: `Connecting you to $.Attributes.contact_name. Please wait.`
4. **Transfer to phone number**: choose *Set dynamically*, Namespace **User defined**, Key **`destination`**. Set **caller ID** to your claimed number. Set a timeout of about 30 seconds.
5. Send the **Call failed**, **Timeout** and **Error** branches to a **Play prompt** ("Sorry, we could not reach $.Attributes.contact_name. Please try again or call 112."), then **Disconnect**.
6. **Publish**. The flow ID is the last part of its ARN (`…/contact-flow/<flow-id>`).

**MediMantra alert** (`MM_CONNECT_ALERT_FLOW_ID`):

1. **Set voice**: *English (India)*, *Kajal*.
2. **Play prompt**: text-to-speech, *Set dynamically*: `This is MediMantra. $.Attributes.patient_name needs help. Please call them now.`
3. A second **Play prompt** with the same message, so it plays twice.
4. **Disconnect**, then **Publish**.

The transfer block supports voice contacts ([Transfer to phone number](https://docs.aws.amazon.com/connect/latest/adminguide/transfer-to-phone-number.html)). Connect runs web calls as voice contacts, but **make one test web call to your own phone** before you rely on the transfer.

## 3. Allow the API to call Connect

Attach this policy to the identity the API and worker run as. On EC2, that is the instance role. Replace the Region, account and instance ID.

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": [
      "connect:StartWebRTCContact",
      "connect:StartOutboundVoiceContact",
      "connect:DescribeContact",
      "connect:StopContact"
    ],
    "Resource": "arn:aws:connect:ap-southeast-1:<account-id>:instance/<instance-id>*"
  }]
}
```

On EC2 with Docker, the containers reach the instance role through instance metadata. Set the metadata **hop limit to 2** (EC2 → Instance → Actions → Instance settings → Modify instance metadata options). Otherwise, put `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` for a user with this policy in `deploy/ec2/.env`.

## 4. Configure MediMantra

Add to `deploy/ec2/.env` on the server:

```bash
MM_CALL_PROVIDER=connect
MM_CONNECT_REGION=ap-southeast-1
MM_CONNECT_INSTANCE_ID=<instance-id>
MM_CONNECT_WEB_FLOW_ID=<web-call-flow-id>
MM_CONNECT_ALERT_FLOW_ID=<alert-flow-id>
MM_CONNECT_SOURCE_NUMBER=+65XXXXXXXX
```

Then restart: `sudo docker compose -f docker-compose.prod.yml up -d --build api worker`.

## 5. Check it

1. Sign in as Kamala and set the help contact to **your own phone**.
2. Open **Get help** and tap **Call … from this device**. Allow the microphone. Your phone should ring. Answer it and talk through the browser. Then hang up.
3. Tap **Get help** and let the countdown finish. Your phone rings and plays the alert. Get help shows **Connected** after you answer, or **Not connected** if you let it ring out.

If the web call fails, the page shows "Calling from this device is not available right now" and keeps the phone link. The API returns `503 web_call_unavailable`, and the server log has the AWS error name.

## Limits and costs

- `StartOutboundVoiceContact` is limited to about 2 calls per second, far above what help calls need. The app also allows 10 web calls per patient per hour (`MM_WEB_CALLS_PER_HOUR`).
- Connect bills per minute for the web leg, plus outbound telephony to India for each transferred or alert call. Check the [Amazon Connect pricing](https://aws.amazon.com/connect/pricing/) for your Region.
- If a call's outcome never resolves, the attempt stays **Not confirmed** and the job goes to review. MediMantra never reports a help call as connected unless Connect confirms it.
