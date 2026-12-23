import QtQuick 2.6
import Sailfish.Silica 1.0
import harbour.burpi 1.0
import "../js/address.js" as Address
import "../js/strings.js" as Strings

// Opens the last BurPi straight away when it answers, and otherwise lists the BurPis found on the
// network, with a field to type an address by hand.
Page {
    id: page

    property string connecting // the base URL being tried, or ""
    property bool _started

    allowedOrientations: Orientation.All

    onStatusChanged: {
        if (status !== PageStatus.Active) return
        app.monitor.url = ""
        if (!_started && app.lastUrl) {
            address.text = Address.display(app.lastUrl)
            connectTo(app.lastUrl)
        } else {
            search()
        }
        _started = true
    }

    function search() {
        found.clear()
        finder.search()
    }

    function connectTo(url) {
        problem.text = ""
        connecting = url
        finder.probe(url)
    }

    function connectManually() {
        var url = Address.normalize(address.text)
        if (!url) {
            problem.text = Strings.t("bad_address")
        } else if (!Address.isLocal(Address.parse(url).host)) {
            problem.text = Strings.t("not_local")
        } else {
            address.focus = false
            connectTo(url)
        }
    }

    function open(url) {
        finder.stop()
        connecting = ""
        app.lastUrl = url
        pageStack.push(Qt.resolvedUrl("BrewPage.qml"), { "base": url })
    }

    BurPiFinder {
        id: finder

        onFound: {
            for (var i = 0; i < found.count; i++) if (found.get(i).url === url) return
            found.append({ "url": url, "name": name, "version": version })
        }
        onProbed: {
            if (url !== page.connecting) return
            if (ok && page.status === PageStatus.Active) {
                page.open(url)
            } else {
                page.connecting = ""
                problem.text = Strings.t("no_answer", Address.display(url))
                if (!searching) page.search()
            }
        }
    }

    ListModel { id: found }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        PullDownMenu {
            MenuItem {
                text: Strings.t("search_again")
                enabled: !finder.searching
                onClicked: page.search()
            }
        }

        Column {
            id: column
            width: parent.width
            spacing: Theme.paddingMedium

            PageHeader { title: "BurPi" }

            Image {
                anchors.horizontalCenter: parent.horizontalCenter
                source: Qt.resolvedUrl("../images/logo.png")
                width: Theme.itemSizeHuge
                height: width
                sourceSize.width: width
                fillMode: Image.PreserveAspectFit
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: Theme.secondaryHighlightColor
                text: page.connecting ? Strings.t("connecting", Address.display(page.connecting))
                    : finder.searching ? Strings.t("searching")
                    : found.count ? Strings.t("found_some") : Strings.t("found_none")
            }

            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                size: BusyIndicatorSize.Medium
                running: finder.searching || page.connecting !== ""
                visible: running
            }

            Repeater {
                model: found

                BackgroundItem {
                    width: column.width
                    height: Theme.itemSizeMedium
                    enabled: !page.connecting
                    onClicked: page.connectTo(model.url)

                    Column {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        anchors.verticalCenter: parent.verticalCenter

                        Label {
                            width: parent.width
                            truncationMode: TruncationMode.Fade
                            textFormat: Text.PlainText
                            text: model.name
                        }
                        Label {
                            width: parent.width
                            truncationMode: TruncationMode.Fade
                            textFormat: Text.PlainText
                            font.pixelSize: Theme.fontSizeSmall
                            color: Theme.secondaryColor
                            text: Address.display(model.url) + "  ·  " + model.version
                                + (model.url === app.lastUrl ? "  ·  " + Strings.t("last_used") : "")
                        }
                    }
                }
            }

            SectionHeader { text: Strings.t("manual_title") }

            TextField {
                id: address
                width: parent.width
                label: Strings.t("manual_label")
                placeholderText: label
                inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                EnterKey.enabled: text.length > 0 && !page.connecting
                EnterKey.iconSource: "image://theme/icon-m-enter-accept"
                EnterKey.onClicked: page.connectManually()
                onTextChanged: problem.text = ""
            }

            Label {
                id: problem
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                visible: text !== ""
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                font.pixelSize: Theme.fontSizeSmall
                color: Theme.errorColor
            }

            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: Strings.t("connect")
                enabled: address.text.length > 0 && !page.connecting
                onClicked: page.connectManually()
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeExtraSmall
                color: Theme.secondaryColor
                text: Strings.t("connect_intro") + " " + Strings.t("manual_help")
            }
        }

        VerticalScrollDecorator {}
    }
}
