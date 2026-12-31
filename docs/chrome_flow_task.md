# Task for Claude (with Claude in Chrome): generate all town images in Google Flow

Start this session from `D:\ai-town` with `claude --chrome`, then say:
"Please follow docs/chrome_flow_task.md"

## Goal
For each of the 44 prompts in `docs/flow_prompts_copy.txt`, generate one image in Google Flow,
download it, and save it as `D:\flow_assets\<file name>` (the file name written above that prompt).

## Steps
1. Create `D:\flow_assets` if it does not exist. Skip any prompt whose target file already exists there
   (so the task can be resumed).
2. In Chrome, use the Google Flow project tab that is already open (flow.google.com/project/...).
   The user is already logged in. If a login or CAPTCHA appears, stop and ask the user.
3. For each prompt, in order:
   - Paste ONLY the English text between the two `----` lines into the "What do you want to create?" box and send it.
   - Image mode, not video. Use the aspect ratio written next to the prompt if Flow offers a setting;
     otherwise add "aspect ratio <ratio>" at the end of the prompt.
   - Wait until the images appear. Pick the one with the cleanest pure white background, whole object
     visible, no text. If none qualifies, regenerate once.
   - Download it (full size).
   - Immediately move the newest file from `%USERPROFILE%\Downloads` to `D:\flow_assets\<file name>`
     (keep the downloaded extension if it is .jpg/.webp; the import script accepts png/jpg/webp).
   - Append a line `<file name>  OK` (or `<file name>  FAILED: reason`) to `D:\flow_assets\log.txt`.
4. After every 8 images, report progress to the user in one line.
5. Do NOT run the import or upload; the main session does that (`scripts/import_flow_images.py`).
6. Do not change any code in this repository and do not commit or push.

## Style consistency
After #1 (bakery) and #2 (alice) are done, if Flow allows adding reference images to a prompt,
add those two images as references for every later prompt.
