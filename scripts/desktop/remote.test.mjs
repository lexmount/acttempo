import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import test from "node:test"
import vm from "node:vm"

function panel() {
  const html = readFileSync(new URL("remote.html", import.meta.url), "utf8")
  const image = {setPointerCapture(){},clientWidth:1024, clientHeight:768}
  const finish = {}
  const document = {
    querySelector: s => s === "img" ? image : s === "#finish" ? finish : {},
    querySelectorAll: () => []
  }
  const calls = []
  const context = {document, setTimeout, clearTimeout, remote: cmd => {calls.push(cmd)}}
  context.window = context
  vm.runInNewContext(html.split("<script>")[1].split("</script>")[0], context)
  return {image,calls, context, finish, click: detail => image.onclick({detail, offsetX:12, offsetY:30})}
}

test("two click events in a double click issue only one guest command", async () => {
  const {context, click, calls} = panel()
  click(1)
  click(2)
  await context.queue
  assert.deepEqual(calls, ["double 12 30"])
})

test("a single click keeps its position before the next command", async () => {
  const {context, click, calls} = panel()
  click(1)
  context.act("return")
  await context.queue
  assert.deepEqual(calls, ["click 12 30", "return"])
})

test("Finish cancels queued and delayed input while the guest is busy", async () => {
  const {context, calls, finish, click} = panel()
  let release
  context.remote = cmd => new Promise(resolve => { calls.push(cmd); release = resolve })
  context.act("apps")
  await Promise.resolve()
  context.act("open")
  click(1)
  finish.onclick()
  release()
  await context.queue
  assert.deepEqual(calls, ["apps"])
})

test("scaled drag sends a single gesture, with no trailing click or outside drop", async () => {
  const {image, calls, click, context} = panel()
  image.clientWidth = 512
  image.clientHeight = 384
  const start = {offsetX:210,offsetY:360,button:0}
  for (const end of [{offsetX:220,offsetY:100},{offsetX:-2,offsetY:120}]) {
    image.onpointerdown(start)
    image.onpointerup(end)
    click(1)
  }
  await context.queue
  assert.deepEqual(calls, ["drag 420 720 440 200"])
})

test("selecting a hover point consumes the browser click but not the next gesture",async()=>{
  const {context, image, click, calls} = panel()
  const event = {button:0, offsetX:12, offsetY:30, pointerId:1, stopImmediatePropagation(){}}
  image.onpointerdown(event)
  context.hoverPoint(event)
  click(1)
  image.onpointerdown(event)
  image.onpointerup(event)
  click(1)
  context.act("return")
  await context.queue
  assert.deepEqual(calls, ["hover 12 30","click 12 30","return"])
})
