// Tiny same-origin OAuth client for the local shop. Keep access tokens in memory.
const $ = (id) => document.getElementById(id);
const resource = new URL(document.body.dataset.resource);
const clientId = "little-shop-browser";
const protocol = "2026-07-28";
const callback = resource.origin + "/";
let tools,
  access,
  nextId = 0;

function error(message) {
  $("error").hidden = !message;
  $("error").textContent = message;
}

function encode(bytes) {
  return btoa(String.fromCharCode(...bytes))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");
}

$("connect").onsubmit = async (event) => {
  event.preventDefault();
  if (location.origin !== resource.origin) {
    error(
      "Open the example at " +
        callback +
        " to use the registered redirect URL.",
    );
    return;
  }
  const state = crypto.randomUUID();
  const verifier = encode(crypto.getRandomValues(new Uint8Array(48)));
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(verifier),
  );
  sessionStorage.setItem("shop-flow", JSON.stringify({ state, verifier }));
  const scope = event.target.elements.write.checked
    ? "mcp:read mcp:write"
    : "mcp:read";
  const query = new URLSearchParams({
    client_id: clientId,
    redirect_uri: callback,
    resource,
    state,
    scope,
    response_type: "code",
    code_challenge: encode(new Uint8Array(digest)),
    code_challenge_method: "S256",
  });
  location.assign("/oauth/authorize/?" + query);
};

async function rpc(method, params = {}) {
  const response = await fetch(resource, {
    method: "POST",
    credentials: "omit",
    headers: {
      Authorization: "Bearer " + access,
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      "MCP-Protocol-Version": protocol,
      "Mcp-Method": method,
      ...(method === "tools/call" ? { "Mcp-Name": params.name } : {}),
    },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: ++nextId,
      method,
      params: {
        ...params,
        _meta: {
          "io.modelcontextprotocol/protocolVersion": protocol,
          "io.modelcontextprotocol/clientCapabilities": {},
          "io.modelcontextprotocol/clientInfo": { name: clientId, version: "1" },
        },
      },
    }),
  });
  if (!response.ok)
    throw new Error(
      "Request failed (" + response.status + "). Reload to reconnect.",
    );
  const reply = await response.json();
  if (reply.error) throw new Error(reply.error.message);
  if (reply.result.isError) throw new Error(reply.result.content[0].text);
  return reply.result;
}

function renderFields() {
  const tool = tools.find((item) => item.name === $("tools").value);
  $("description").textContent = tool.description;
  $("args").replaceChildren();
  for (const [key, field] of Object.entries(tool.inputSchema.properties)) {
    const label = document.createElement("label");
    label.textContent = key;
    const input = document.createElement("input");
    input.name = key;
    input.type = field.type === "integer" ? "number" : "text";
    input.required = tool.inputSchema.required?.includes(key) ?? false;
    input.value =
      field.default ?? { sku: "mug", product: "mug", quantity: 1 }[key] ?? "";
    if (field.minimum !== undefined) input.min = field.minimum;
    if (field.maximum !== undefined) input.max = field.maximum;
    label.append(input);
    $("args").append(label);
  }
  $("run").textContent = tool.annotations.readOnlyHint
    ? "Run tool"
    : "Create order";
  $("status").textContent = "Ready";
  $("result").textContent = "Run a tool to see its result.";
}

$("tools").onchange = renderFields;
$("call").onsubmit = async (event) => {
  event.preventDefault();
  const args = {};
  for (const input of $("args").querySelectorAll("input")) {
    if (input.value)
      args[input.name] =
        input.type === "number" ? input.valueAsNumber : input.value;
  }
  $("run").disabled = $("tools").disabled = true;
  $("status").textContent = "Running…";
  try {
    const response = await rpc("tools/call", {
      name: $("tools").value,
      arguments: args,
    });
    const content = response.content[0].text;
    $("result").textContent = JSON.stringify(JSON.parse(content), null, 2);
    $("status").textContent = "Success";
  } catch (err) {
    $("result").textContent = err.message;
    $("status").textContent = "Error";
  } finally {
    $("run").disabled = $("tools").disabled = false;
  }
};

async function finish() {
  const params = new URLSearchParams(location.search);
  if (!params.has("code") && !params.has("error")) return;
  history.replaceState(null, "", "/");
  const flow = JSON.parse(sessionStorage.getItem("shop-flow"));
  sessionStorage.removeItem("shop-flow");
  if (
    !flow ||
    params.get("state") !== flow.state ||
    location.origin !== resource.origin
  ) {
    throw new Error("This connection has expired. Connect again.");
  }
  if (params.has("error"))
    throw new Error("Connection declined. No access was granted.");
  if (params.get("iss") !== resource.origin + "/oauth")
    throw new Error("Unexpected issuer.");
  const response = await fetch("/oauth/token/", {
    method: "POST",
    credentials: "omit",
    body: new URLSearchParams({
      client_id: clientId,
      grant_type: "authorization_code",
      resource,
      code: params.get("code"),
      redirect_uri: callback,
      code_verifier: flow.verifier,
    }),
  });
  if (!response.ok)
    throw new Error("Could not finish authorization. Connect again.");
  access = (await response.json()).access_token;
  tools = (await rpc("tools/list")).tools;
  for (const tool of tools) $("tools").add(new Option(tool.name, tool.name));
  const account = await rpc("tools/call", { name: "my_store", arguments: {} });
  $("store").textContent = account.structuredContent.store;
  $("tools").value = "orders_list";
  renderFields();
  $("start").hidden = true;
  $("explorer").hidden = false;
  $("tools").focus();
}
finish().catch((err) => error(err.message));
