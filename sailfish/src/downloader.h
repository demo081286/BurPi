#ifndef DOWNLOADER_H
#define DOWNLOADER_H

#include <QNetworkAccessManager>
#include <QObject>

/**
 * Saves brew logs (ZIP, CSV, JSON, text) from BurPi in the phone's Downloads folder. Sailfish's
 * web view can download files itself, but the page then stays blank afterwards.
 */
class Downloader : public QObject
{
    Q_OBJECT

public:
    explicit Downloader(QObject *parent = nullptr);

    Q_INVOKABLE void download(const QString &url);

    /** The file name in a Content-Disposition header, without any folders; "" if there is none. */
    static QString fileName(const QByteArray &contentDisposition);

signals:
    void saved(const QString &name);
    void failed(const QString &name);

private:
    static QString save(const QString &name, const QByteArray &data);

    QNetworkAccessManager m_network;
};

#endif
