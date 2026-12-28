// Taps the interface with real touch events. Run it with: qmltestrunner -input tests
import QtQuick
import QtTest
import "../quickshell"

Item {
    width: 1440; height: 900        // a 2880 x 1800 screen at 200%

    BarView { id: bar; width: 1376; workspaces: [{ idx: 1, active: true }, { idx: 2, active: false }]; title: "Files" }
    KeysView { id: keys; y: 100 }
    LauncherView { id: menu; y: 160; apps: Array.from({ length: 30 }, (_, i) => ({ name: "App " + String(i).padStart(2, "0") })) }
    LoginView { id: lock; anchors.fill: parent; visible: false; time: "08:30"; date: "Saturday"; user: "sakura" }
    VaporLogin { id: vapor; anchors.fill: parent; visible: false; time: "08:30"; date: "Saturday"; user: "sakura" }

    SignalSpy { id: space; target: bar; signalName: "workspaceClicked" }
    SignalSpy { id: picked; target: keys; signalName: "picked" }
    SignalSpy { id: launched; target: menu; signalName: "launched" }
    SignalSpy { id: wanted; target: menu; signalName: "keyboardWanted" }
    SignalSpy { id: submitted; signalName: "submitted" }

    TestCase {
        name: "Touch"
        property Item login            // the screen that is being tested
        when: windowShown

        function find(item, test) {
            if (item.visible === false) return null;
            if (test(item)) return item;
            for (const c of [...(item.children ?? [])]) { const f = find(c, test); if (f) return f; }
            return null;
        }
        function tap(item, x, y) {
            const t = touchEvent(item);
            t.press(1, item, x ?? item.width / 2, y ?? item.height / 2).commit(); wait(30);
            t.release(1, item, x ?? item.width / 2, y ?? item.height / 2).commit(); wait(30);
        }
        function pad() { return find(login, i => i.keyAt !== undefined); }
        function key(text) {
            const p = pad(), k = p.keys.find(k => k.text === text);
            verify(k, "no key " + text);
            tap(p, k.x + k.w / 2, k.row * (p.rowHeight + p.gap) + p.rowHeight / 2);
        }
        function write(text) {
            for (const c of text) {
                if (c === " ") { key("Space"); continue; }
                if (!pad().keys.some(k => k.text === c)) {
                    if (/[A-Z]/.test(c)) { if (pad().sheet === "signs") key("abc"); key("Shift"); }
                    else if (/[a-z]/.test(c)) key("abc");
                    else key("#+=");
                }
                key(c);
            }
        }

        function test_1_workspace() { tap(bar, bar.children[0].width + 8 + 8 + 44 + 20, 3); compare(space.count, 1); compare(space.signalArguments[0][0], 2); }
        function test_2_buttons() {
            ["keyboard", "touch", "apps"].forEach((action, i) => {
                const b = keys.children[i];
                verify(b.width >= 44 && b.height >= 44);
                tap(b);
                compare(picked.signalArguments[i][0], action);
                verify(!b.lit, "button stays lit after a tap");
            });
            keys.touch = false;
            verify(!keys.children[0].visible, "keyboard button shows while touch is off");
            verify(keys.children[1].visible && keys.children[2].visible);
        }
        function test_3_menu() {
            tap(menu, 100, 32); compare(wanted.count, 1);
            const list = find(menu, i => i.contentY !== undefined && i.count !== undefined);
            const t = touchEvent(list);                          // drag to scroll, which must not open an app
            t.press(1, list, 200, 400).commit();
            for (let y = 380; y >= 100; y -= 20) { t.move(1, list, 200, y).commit(); wait(8); }
            t.release(1, list, 200, 100).commit(); wait(600);
            verify(list.contentY > 100, "list did not scroll"); compare(launched.count, 0);
            tryCompare(list, "moving", false, 8000);              // a tap on a moving list only stops it
            tap(list, 200, 90); compare(launched.count, 1);
        }
        function test_4_login_data() { return [{ tag: "niri lock", screen: lock }, { tag: "Vapor login", screen: vapor }]; }
        function test_4_login(row) {
            menu.visible = keys.visible = bar.visible = lock.visible = vapor.visible = false;
            login = row.screen; login.visible = true;
            submitted.target = login; submitted.clear();
            const field = find(login, i => i.echoMode !== undefined);
            tap(field); verify(login.typing, "keyboard did not open");
            const all = " !\"#$%&'()*+,-./0123456789:;<=>?@AZ[\\]^_`az{|}~";
            write(all); compare(field.text, all);
            key("Delete"); compare(field.text, all.slice(0, -1));
            login.clear(); write("Petal 1!"); key("Enter");
            compare(submitted.count, 1); compare(submitted.signalArguments[0][0], "Petal 1!");
            // two thumbs at once
            key("abc"); login.clear();
            const p = pad(), a = p.keys.find(k => k.text === "a"), l = p.keys.find(k => k.text === "l"), t = touchEvent(p), y = 2 * (p.rowHeight + p.gap) + 20;
            t.press(1, p, a.x + 20, y).commit(); t.stationary(1).press(2, p, l.x + 20, y).commit(); wait(30);
            t.release(1, p, a.x + 20, y).release(2, p, l.x + 20, y).commit(); wait(30);
            compare(field.text, "al");
            compare(Object.keys(p.held).length, 0);
            verify(login.children && pad().y > field.mapToItem(login, 0, field.height).y, "keyboard covers the password field");
            key("Hide"); verify(!login.typing);
        }
        function test_5_change_desktop_by_keyboard() {
            menu.visible = keys.visible = bar.visible = lock.visible = false; vapor.visible = true;
            const names = ["Niri", "Vapor"];
            let at = 0;
            const show = () => vapor.buttons = [{ text: names[at], act: () => { at = 1 - at; show(); } }];
            show(); vapor.clear();
            keyClick(Qt.Key_Tab); keyClick(Qt.Key_Return); compare(vapor.buttons[0].text, "Vapor");
            keyClick(Qt.Key_Return); compare(vapor.buttons[0].text, "Niri");
            keyClick(Qt.Key_Escape); keyClick("a");
            compare(find(vapor, i => i.echoMode !== undefined).text, "a");
        }
    }
}
