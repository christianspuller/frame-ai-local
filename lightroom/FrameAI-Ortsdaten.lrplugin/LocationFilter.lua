local files = import 'LrFileUtils'
local paths = import 'LrPathUtils'
local strings = import 'LrStringUtils'
local tasks = import 'LrTasks'

local function normalize(name)
    name = strings.lower(name)
    -- macOS volumes can return decomposed accents in the original path.
    name = name:gsub('ä', 'ä'):gsub('ö', 'ö'):gsub('ü', 'ü'):gsub('ž', 'ž')
    name = name:gsub('^%d%d%d%d%-%d%d[%s_-]+', '')
    name = name:gsub('%s*%-%s*', ' ')
    return name:gsub('%s+', ' '):match('^%s*(.-)%s*$')
end

local entries = require 'Places'
local localPlaces = paths.child(_PLUGIN.path, 'PlacesLocal.lua')
if files.exists(localPlaces) == 'file' then
    entries = require 'PlacesLocal'
end

local places = {}
for _, entry in ipairs(entries) do
    places[normalize(entry[1])] = entry
end

local function findPlace(path)
    local folders = {}
    local parent = path:match('^(.*)/[^/]+$') or ''
    for folder in parent:gmatch('[^/]+') do
        folders[#folders + 1] = folder
    end
    for index = #folders, 1, -1 do
        local folder = folders[index]
        local place = places[normalize(folder)]
        if place then return place end
        -- A different dated folder is a separate shoot, even if nested.
        if folder:match('^%d%d%d%d%-%d%d[%s_-]') then return nil end
    end
end

local function shellQuote(value)
    return "'" .. value:gsub("'", "'\\''") .. "'"
end

local function writePlace(exiftool, path, place)
    local condition = 'not ($City or $Country or $CountryCode or $Location or $SubLocation'
        .. ' or $LocationCreated or $LocationShown or $GPSLatitude or $GPSLongitude)'
    local args = { exiftool, '-q', '-overwrite_original', '-if', condition }
    if place[2] then args[#args + 1] = '-XMP-photoshop:City=' .. place[2] end
    args[#args + 1] = '-XMP-photoshop:Country=' .. place[3]
    if place[4] then args[#args + 1] = '-XMP-iptcCore:Location=' .. place[4] end
    args[#args + 1] = path
    for index, value in ipairs(args) do args[index] = shellQuote(value) end
    local status = tasks.execute(table.concat(args, ' '))
    return status == 0 or status == 2
end

return {
    postProcessRenderedPhotos = function(_, context)
        local exiftool
        for _, binary in ipairs({ '/opt/homebrew/bin/exiftool', '/usr/local/bin/exiftool' }) do
            if files.exists(binary) == 'file' then
                exiftool = binary
                break
            end
        end

        for source, target in context:renditions() do
            local ok, path = source:waitForRender()
            local message
            if ok then
                local original = source.photo:getRawMetadata('path')
                if original and path ~= original and target.destinationPath ~= original
                    and context.propertyTable.LR_format == 'JPEG'
                    and path:lower():match('%.jpe?g$') then
                    local place = findPlace(original)
                    if place and not exiftool then
                        ok = false
                        message = 'ExifTool fehlt. Bitte auf dem Mac mit brew install exiftool installieren.'
                    elseif place and not writePlace(exiftool, path, place) then
                        ok = false
                        message = 'frame.AI konnte die Ortsmetadaten nicht in die JPEG-Ausgabe schreiben.'
                    end
                end
                if ok and path ~= target.destinationPath then
                    ok, message = files.move(path, target.destinationPath)
                end
            else
                message = path
            end
            target:renditionIsDone(ok, message)
        end
    end,
}
