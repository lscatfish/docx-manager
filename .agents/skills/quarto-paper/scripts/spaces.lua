-- Quarto has resolved cross-references before this filter runs.
local nbsp, narrow, figure = utf8.char(0x00a0), utf8.char(0x202f), utf8.char(0x2007)
local labels = { ["图"] = true, ["表"] = true, ["式"] = true,
                 ["小节"] = true, ["章"] = true, ["节"] = true }

function Inlines(inlines)
  local result = pandoc.List()
  for i, current in ipairs(inlines) do
    if current.t == "Str" then
      local text = current.text:gsub(nbsp, " "):gsub(narrow, " "):gsub(figure, " ")
      local prev, next_item = inlines[i - 1], inlines[i + 1]
      local crossref_gap = current.text ~= text and text:match("^ +$")
        and prev and prev.t == "Str" and labels[prev.text]
        and next_item and next_item.t == "Str" and next_item.text:match("^%d")
      if not crossref_gap then
        if text:match("^ +$") then
          result:insert(pandoc.Space())
        else
          current.text = text
          result:insert(current)
        end
      end
    else
      result:insert(current)
    end
  end
  return result
end
