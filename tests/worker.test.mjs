import assert from "node:assert/strict";
import test from "node:test";
import worker, {settings} from "../cloud/worker.mjs";

const id = "a".repeat(32);
const token = "reader-secret".repeat(4);
const jobToken = "publisher-secret".repeat(4);
const sample = {rules:[{id,kind:"threshold",interval:"1d",value:100,cooldown:10}],subscription:null};

function environment(limit = true) {
  const state = new Map();
  return {
    RESEARCH_TOKEN:token, JOB_TOKEN:jobToken,
    THROTTLE:{limit:async () => ({success:limit})},
    STATE:{
      async get(key,type) {
        if (!state.has(key)) return null;
        const value = state.get(key);
        if (type === "json") return JSON.parse(value);
        if (type === "stream") return new Blob([value]).stream();
        return value;
      },
      async put(key, value) { state.set(key, typeof value === "string" ? value : await new Response(value).text()); },
      async list({prefix,limit}) { return {keys:[...state.keys()].filter(k=>k.startsWith(prefix)).slice(0,limit).map(name=>({name}))}; },
    },
    ASSETS:{fetch:async () => new Response("public shell")},
  };
}
function call(env,path,secret,body) {
  return worker.fetch(new Request("https://example.test"+path,{
    method:body === undefined ? "GET" : "PUT",
    headers:secret ? {Authorization:"Bearer "+secret} : {},
    body:body === undefined ? undefined : JSON.stringify(body),
  }),env);
}

test("public shell and private reader and publisher authorization", async () => {
  const env = environment();
  assert.equal(await (await call(env,"/")).text(),"public shell");
  assert.equal((await call(env,"/api/snapshot")).status,401);
  assert.equal((await call(env,"/internal/snapshot",token)).status,401);
  assert.equal((await call(env,"/api/snapshot",jobToken)).status,401);
  assert.equal((await call(env,"/internal/snapshot",jobToken,{intervals:{"1d":{status:"historical"}}})).status,200);
  const read = await call(env,"/api/snapshot",token);
  assert.equal(read.headers.get("Cache-Control"),"no-store");
  assert.equal((await read.json()).intervals["1d"].status,"historical");
});

test("validated rule storage and alert history", async () => {
  const env = environment(), device = "/api/device/"+id;
  assert.equal((await call(env,device,token,{...sample,rules:[sample.rules[0],sample.rules[0]]})).status,422);
  assert.equal((await call(env,device,token,sample)).status,200);
  assert.equal((await call(env,"/internal/events/"+id,jobToken,[{body:"fixture"}])).status,200);
  assert.deepEqual(await (await call(env,device,token)).json(),{rules:sample.rules,enabled:false,history:[{body:"fixture"}]});
  assert.equal((await (await call(env,"/internal/devices",jobToken)).json())[0].id,id);
});

test("push destinations are restricted and rate limiting happens before reads", async () => {
  const keys = {p256dh:"a".repeat(87),auth:"b".repeat(22)};
  assert.throws(() => settings({...sample,subscription:{endpoint:"https://fcm.googleapis.com@localhost/a",keys}}));
  assert.equal(settings({...sample,subscription:{endpoint:"https://fcm.googleapis.com/fcm/send/a",keys}}).subscription.endpoint,
    "https://fcm.googleapis.com/fcm/send/a");
  assert.equal((await call(environment(false),"/api/snapshot",token)).status,429);
});

test("stored endpoints are canonical strings for the Python delivery job", () => {
  const keys = {p256dh:"a".repeat(87), auth:"b".repeat(22)};
  const validate = endpoint => settings({...sample, subscription:{endpoint, keys}}).subscription.endpoint;
  for (const value of [["https://fcm.googleapis.com/a"], "https://fcm.googleapis.com///", "https://["]) {
    assert.throws(() => validate(value));
  }
  assert.equal(validate("https://FCM.GOOGLEAPIS.COM:443/a"), "https://fcm.googleapis.com/a");
});
