-- Refuses a request that asks Anthropic itself to open an address or to run code, and one that can't be read for sure.
-- Else a command in the agent could send the words of a chat to any site. It looks at each "type" in the JSON, however
-- deep. All words of a chat are inside one text, so they never count.
local OPENS = {"^url$", "^web_fetch", "^mcp_", "^code_execution"}
-- What has a date in its type is a tool of Anthropic. All others are refused, also the ones that are new.
local KNOWN = {"^web_search_", "^tool_search_", "^advisor_", "^clear_", "^compact_"}

local function is_one_of(word, list)
  for _, each in ipairs(list) do
    if word:find(each) then return true end
  end
end

local function is_refused(body)
  if body:find("\0", 1, true) then return true end -- Another encoding than UTF-8.
  local at, key = 1, nil
  while true do
    local from = body:find('"', at, true)
    if not from then return false end
    local to = from + 1
    while true do
      to = body:find('["\\]', to)
      if not to then return true end -- The text has no end.
      if body:byte(to) == 34 then break end
      to = to + 2
    end
    local word = body:sub(from + 1, math.min(to - 1, from + 300)) -- No name and no type is longer.
    at = to + 1
    local is_key = body:find("^%s*:", at)
    if is_key or key == "type" then
      if word:find("\\u00[2-7]") then return true end -- A usual letter, written in a way that nobody needs.
    end
    if is_key then
      key = word:lower()
      if key == "mcp_servers" then return true end
    else
      if key == "type" and (is_one_of(word, OPENS) or word:find("_%d%d%d%d%d%d%d%d$") and not is_one_of(word, KNOWN)) then
        return true
      end
      key = nil
    end
  end
end

function envoy_on_request(handle)
  local headers = handle:headers()
  local kind = (headers:get("content-type") or ""):lower():gsub("%s", "")
  local is_plain = not headers:get("content-encoding") and (kind == "application/json" or kind == "application/json;charset=utf-8")
  local body = is_plain and handle:body()
  -- After an error in this file, Envoy would let the request through. So an error counts as a refusal too.
  local is_read, refused = pcall(function() return not body or is_refused(tostring(body:getBytes(0, body:length()))) end)
  if not is_read or refused then
    -- After 400, the engine tries three more times. After 403, Raven would say that Claude refuses the owner's login.
    handle:respond({[":status"] = "451", ["content-type"] = "application/json"},
      '{"type": "error", "error": {"type": "invalid_request_error", "message": "Raven\'s proxy refused this request. Anthropic may open no address and run no code for it."}}')
  end
end
