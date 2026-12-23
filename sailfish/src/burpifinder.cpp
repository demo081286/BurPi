#include "burpifinder.h"

#include <QHostAddress>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkInterface>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QTcpSocket>

namespace {
const quint16 Port = 8080;
const int ParallelConnects = 48;
const int ConnectTimeoutMs = 600;
const int AnswerTimeoutMs = 3000;
const qint64 MaxAnswerBytes = 4 * 1024 * 1024;

// WiFi, a cable, or the phone's own hotspot. Never the mobile network, which can also hand out
// 10.x addresses.
bool isLocalNetwork(const QString &interfaceName)
{
    static const char *const prefixes[] = { "wlan", "eth", "rndis", "usb", "tether", "bridge", "br-" };
    for (const char *prefix : prefixes) {
        if (interfaceName.startsWith(QLatin1String(prefix)))
            return true;
    }
    return false;
}

bool isPrivate(const QHostAddress &address)
{
    return address.isInSubnet(QHostAddress(QStringLiteral("10.0.0.0")), 8)
        || address.isInSubnet(QHostAddress(QStringLiteral("172.16.0.0")), 12)
        || address.isInSubnet(QHostAddress(QStringLiteral("192.168.0.0")), 16);
}
}

BurPiFinder::BurPiFinder(QObject *parent)
    : QObject(parent)
{
    m_network.setProxy(QNetworkProxy::NoProxy);
}

BurPiFinder::~BurPiFinder()
{
    stop();
}

void BurPiFinder::search()
{
    stop();
    m_queue = candidates();
    setSearching(true);
    if (m_queue.isEmpty()) {
        // Not on WiFi. Finish later, so the page sees the search start and end.
        const int generation = m_generation;
        QTimer::singleShot(500, this, [this, generation]() {
            if (generation == m_generation)
                finishIfDone();
        });
        return;
    }
    for (int i = 0; i < ParallelConnects; ++i)
        connectNext();
}

void BurPiFinder::stop()
{
    ++m_generation;
    m_queue.clear();
    m_asking = 0;
    const QList<QTcpSocket *> sockets = m_sockets;
    m_sockets.clear();
    for (QTcpSocket *socket : sockets) {
        socket->disconnect(this);
        socket->abort();
        socket->deleteLater();
    }
    setSearching(false);
}

void BurPiFinder::probe(const QString &url)
{
    ask(url, false);
}

void BurPiFinder::setSearching(bool searching)
{
    if (searching == m_searching)
        return;
    m_searching = searching;
    emit searchingChanged();
}

void BurPiFinder::connectNext()
{
    if (m_queue.isEmpty())
        return;
    const QString address = m_queue.takeFirst();
    QTcpSocket *socket = new QTcpSocket(this);
    socket->setProxy(QNetworkProxy::NoProxy);
    m_sockets.append(socket);

    connect(socket, &QTcpSocket::connected, this, [this, socket, address]() {
        ask(QStringLiteral("http://%1:%2/").arg(address).arg(Port), true);
        release(socket);
    });
    connect(socket, static_cast<void (QAbstractSocket::*)(QAbstractSocket::SocketError)>(&QAbstractSocket::error),
            this, [this, socket]() { release(socket); });
    // The socket is the context object, so the timer dies with it.
    QTimer::singleShot(ConnectTimeoutMs, socket, [this, socket]() { release(socket); });
    socket->connectToHost(address, Port);
}

void BurPiFinder::release(QTcpSocket *socket)
{
    if (!m_sockets.removeOne(socket))
        return;
    socket->disconnect(this);
    socket->abort();
    socket->deleteLater();
    connectNext();
    finishIfDone();
}

void BurPiFinder::finishIfDone()
{
    if (m_queue.isEmpty() && m_sockets.isEmpty() && m_asking == 0)
        setSearching(false);
}

void BurPiFinder::ask(const QString &url, bool fromSearch)
{
    const int generation = m_generation;
    if (fromSearch)
        ++m_asking;

    QNetworkRequest request(QUrl(url + QStringLiteral("api/state")));
    QNetworkReply *reply = m_network.get(request); // doesn't follow redirects
    QTimer::singleShot(AnswerTimeoutMs, reply, [reply]() { reply->abort(); });
    connect(reply, &QNetworkReply::downloadProgress, reply, [reply](qint64 received, qint64) {
        if (received > MaxAnswerBytes)
            reply->abort();
    });
    connect(reply, &QNetworkReply::finished, this, [this, reply, url, fromSearch, generation]() {
        reply->deleteLater();
        QJsonObject state;
        if (reply->error() == QNetworkReply::NoError
                && reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() == 200)
            state = QJsonDocument::fromJson(reply->readAll()).object();
        const bool ok = state.contains(QStringLiteral("kettles")) && state.contains(QStringLiteral("version"));

        if (!fromSearch) {
            emit probed(url, ok);
            return;
        }
        if (generation != m_generation)
            return;
        --m_asking;
        if (ok) {
            const QString name = state.value(QStringLiteral("name")).toString().trimmed();
            emit found(url, name.isEmpty() ? QStringLiteral("BurPi") : name,
                       state.value(QStringLiteral("version")).toString());
        }
        finishIfDone();
    });
}

QStringList BurPiFinder::candidates()
{
    QStringList out;
    const QList<QNetworkInterface> interfaces = QNetworkInterface::allInterfaces();
    for (const QNetworkInterface &interface : interfaces) {
        if (!interface.flags().testFlag(QNetworkInterface::IsUp) || !isLocalNetwork(interface.name()))
            continue;
        const QList<QNetworkAddressEntry> entries = interface.addressEntries();
        for (const QNetworkAddressEntry &entry : entries) {
            if (entry.ip().protocol() != QAbstractSocket::IPv4Protocol || !isPrivate(entry.ip()))
                continue;
            const quint32 network = entry.ip().toIPv4Address() & 0xffffff00u;
            for (quint32 i = 1; i < 255; ++i) {
                const QString address = QHostAddress(network + i).toString();
                if (!out.contains(address))
                    out.append(address);
            }
        }
    }
    return out;
}
