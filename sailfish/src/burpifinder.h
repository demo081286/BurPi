#ifndef BURPIFINDER_H
#define BURPIFINDER_H

#include <QNetworkAccessManager>
#include <QObject>
#include <QStringList>
#include <QTimer>

class QTcpSocket;

/**
 * Finds BurPis on the local network: tries port 8080 on every address in the phone's own /24
 * networks, and asks the ones that answer for GET /api/state to make sure they are a BurPi.
 *
 * Avahi/mDNS isn't available to apps in the Jolla Store, so unlike the Android app this doesn't
 * see BurPis on other ports. Those are typed in by hand.
 */
class BurPiFinder : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool searching READ searching NOTIFY searchingChanged)

public:
    explicit BurPiFinder(QObject *parent = nullptr);
    ~BurPiFinder();

    bool searching() const { return m_searching; }

    Q_INVOKABLE void search();
    Q_INVOKABLE void stop();

    /** Asks one base URL ("http://192.168.1.50:8080/") whether it is a BurPi; see probed(). */
    Q_INVOKABLE void probe(const QString &url);

signals:
    void searchingChanged();
    void found(const QString &url, const QString &name, const QString &version);
    void probed(const QString &url, bool ok);

private:
    void setSearching(bool searching);
    void connectNext();
    void release(QTcpSocket *socket);
    void finishIfDone();
    void ask(const QString &url, bool fromSearch);
    static QStringList candidates();

    QNetworkAccessManager m_network;
    QStringList m_queue;
    QList<QTcpSocket *> m_sockets;
    int m_asking = 0;
    int m_generation = 0;
    bool m_searching = false;
};

#endif
