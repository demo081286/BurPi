#include "downloader.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QRegularExpression>
#include <QStandardPaths>

Downloader::Downloader(QObject *parent)
    : QObject(parent)
{
    m_network.setProxy(QNetworkProxy::NoProxy);
}

void Downloader::download(const QString &url)
{
    const QUrl address(url);
    QNetworkReply *reply = m_network.get(QNetworkRequest(address)); // doesn't follow redirects
    connect(reply, &QNetworkReply::finished, this, [this, reply, address]() {
        reply->deleteLater();
        QString name = fileName(reply->rawHeader("Content-Disposition"));
        if (name.isEmpty())
            name = QStringLiteral("burpi-") + address.fileName();
        const bool ok = reply->error() == QNetworkReply::NoError
            && reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() == 200;
        const QString savedAs = ok ? save(name, reply->readAll()) : QString();
        if (savedAs.isEmpty())
            emit failed(name);
        else
            emit saved(savedAs);
    });
}

QString Downloader::fileName(const QByteArray &contentDisposition)
{
    static const QRegularExpression pattern(QStringLiteral("filename=\"?([^\";]+)\"?"));
    const QString name = pattern.match(QString::fromUtf8(contentDisposition)).captured(1).trimmed();
    const QString plain = name.section(QLatin1Char('/'), -1).section(QLatin1Char('\\'), -1);
    return plain.startsWith(QLatin1Char('.')) ? QString() : plain;
}

// Never overwrites: "brews.zip", "brews (2).zip", ... Returns the name used, or "" on failure.
QString Downloader::save(const QString &name, const QByteArray &data)
{
    const QDir folder(QStandardPaths::writableLocation(QStandardPaths::DownloadLocation));
    if (!folder.mkpath(QStringLiteral(".")))
        return QString();
    const QFileInfo info(name);
    QString candidate = name;
    for (int n = 2; folder.exists(candidate); ++n) {
        candidate = QStringLiteral("%1 (%2)").arg(info.completeBaseName()).arg(n);
        if (!info.suffix().isEmpty())
            candidate += QLatin1Char('.') + info.suffix();
    }
    QFile file(folder.filePath(candidate));
    if (!file.open(QIODevice::WriteOnly))
        return QString();
    if (file.write(data) != data.size() || !file.flush()) {
        file.remove();
        return QString();
    }
    return candidate;
}
