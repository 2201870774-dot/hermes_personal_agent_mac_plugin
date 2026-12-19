import Cocoa
import WebKit

// No production bridge is registered. Only bundled fixture responses are accepted.
final class Capture: NSObject, NSApplicationDelegate, WKScriptMessageHandler {
    let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
    let output = URL(fileURLWithPath: CommandLine.arguments[1])
    var web: WKWebView!
    var window: NSWindow!
    var width = 940
    var height = 680
    var index = 0
    func applicationDidFinishLaunching(_ notification: Notification) {
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        cfg.userContentController.add(self, name: "panel")
        window = NSWindow(contentRect: NSMakeRect(0,0,940,680), styleMask: [.borderless], backing: .buffered, defer: false)
        web = WKWebView(frame: window.contentView!.bounds, configuration: cfg)
        window.contentView = web
        let file = root.appendingPathComponent("dashboard/index.html")
        web.loadHTMLString(try! String(contentsOf: file, encoding: .utf8), baseURL: nil)
        DispatchQueue.main.asyncAfter(deadline: .now()+60) { exit(6) }
    }
    func userContentController(_ controller: WKUserContentController, didReceive msg: WKScriptMessage) {
        guard let req = msg.body as? [String:String], req["action"] == "", index == 0 else {exit(2)}
        var js = ""
        for name in ["empty","paused","legacy","project","trial","share","recall","partial","normal"] {
            let file = output.appendingPathComponent("samples/\(name).json")
            let payload = try! Data(contentsOf:file).base64EncodedString()
            js += """
            requested='\(name)'==='project'?'示例项目':'个人';
            if(!receive('\(payload)')||!smokeTest())throw Error('\(name)');
            """
            if name == "legacy" {
                js += """
                if(!$('.stats'))throw Error('legacy');
                for(const [title,to] of [['看阅读轨迹','reading'],['查看依据','interactions'],['用量与控制','controls']]){
                  go('home');[...page.querySelectorAll('button')].find(b=>b.textContent.startsWith(title)).click();
                  if(tab!==to)throw Error(title)
                }
                go('home');
                """
            }
            if name == "project" {
                js += """
                if(page.textContent.includes('示例候选内容')||$('#globalReading').open||!page.innerText.includes('示例项目'))throw Error('project');
                $('#globalReading').open=true;$('#toBook').click();$('#page button').click();
                if(!$('#globalReading').open||scope!=='示例项目')throw Error('return');
                """
            }
            if name == "partial" {
                js += """
                if(!page.innerText.includes('未绑定')||!page.innerText.includes('画像暂不可用')||$('#toShare'))throw Error('degraded');
                """
            }
            if name == "share" || name == "recall" {
                let target = name == "share" ? "b1" : "e1"
                js += """
                if(!$('#toShare')||page.textContent.includes('示例候选内容')!==('\(name)'==='share'))throw Error('candidate');
                for(const [button,route] of [['toShare','contacts'],['toRecords','records']]){
                  document.getElementById(button).click();
                  if(tab!==route)throw Error('detail');
                  page.querySelector('[id^="ref-"]').click();
                  if(!document.getElementById('\(target)')?.classList.contains('flash'))throw Error('source');
                  $('.returnBar button').click();if(tab!==route)throw Error('return detail');
                  $('.returnBar button').click();if(tab!=='home')throw Error('return home')
                }
                """
            }
            if name == "trial" {
                js += """
                for(const [id,target] of [['toTrial','trial9'],['toBook','g3']]){
                  document.getElementById(id).click();
                  if(!document.getElementById(target)?.classList.contains('flash'))throw Error(id);
                  $('#page button').click()
                }
                """
            }
        }
        js += """
        if(!page.innerText.includes('储能实验'))throw Error('book fallback');
        $('.profileBtn').click();if(!dossier.open||!dossier.innerText.includes('设定版本'))throw Error('profile');
        dossier.close();
        for(const [id,target] of [['toSignal','s3'],['toBook','b1']]){
          document.getElementById(id).click();
          if(!document.getElementById(target)?.classList.contains('flash'))throw Error(id);
          $('#page button').click()
        }
        for(const [from,title,to] of [['contacts','打扰偏好','preferences'],['contacts','联系记录','records'],
          ['portrait','试调与偏好','interactions'],['portrait','联系反馈','records']]){
          go(from);
          const b=[...page.querySelectorAll('button')].find(b=>b.textContent.startsWith(title));
          if(!b)throw Error(title);b.click();if(tab!==to)throw Error(title)
        }
        """
        web.evaluateJavaScript("(()=>{\(js)return true})()") { result,error in
            guard result as? Bool == true else {print((error as NSError?)?.userInfo as Any);exit(3)}
            self.web.evaluateJavaScript("go('home');$('.profileBtn').click()") { _,_ in
                DispatchQueue.main.asyncAfter(deadline: .now()+0.18) {
                    self.web.takeSnapshot(with:nil) { image,_ in
                        guard let tiff = image?.tiffRepresentation,
                              let png = NSBitmapImageRep(data:tiff)?.representation(using:.png, properties:[:])
                        else {exit(8)}
                        try! png.write(to:self.output.appendingPathComponent("profile.png"))
                        self.web.evaluateJavaScript("dossier.close()") { _,_ in self.capture() }
                    }
                }
            }
        }
    }
    func capture() {
        if index == 10 {
            if width == 1280 {
                web.evaluateJavaScript("!receive('') && d===null && page.innerText.includes('未能读取')") { ok,_ in
                    exit(ok as? Bool == true ? 0 : 5)
                }
                return
            }
            index = 0; width = 1280; height = 800
            window.setContentSize(NSSize(width:width,height:height))
        }
        let js = """
        (()=>{document.querySelectorAll('nav button')[\(index)].click();
        if(tab!==Object.keys(routes)[\(index)]||innerWidth!==\(width)||innerHeight!==\(height)||page.childElementCount<2||document.body.scrollWidth>innerWidth)throw Error('layout');
        return [innerWidth,innerHeight,tab,routes[tab][0],document.body.scrollHeight].join(' ')})()
        """
        web.evaluateJavaScript(js) { result, error in
            guard let info = result as? String else {print((error as NSError?)?.userInfo as Any);exit(4)}
            print(info)
            DispatchQueue.main.asyncAfter(deadline:.now()+0.12) {
                self.web.takeSnapshot(with:nil) { image,_ in
                    guard let tiff = image?.tiffRepresentation, let png = NSBitmapImageRep(data:tiff)?.representation(using:.png,properties:[:]) else {exit(7)}
                    try! png.write(to:self.output.appendingPathComponent("\(self.width)-\(self.index).png"))
                    self.index += 1
                    self.capture()
                }
            }
        }
    }
}
let app = NSApplication.shared
let delegate = Capture()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
