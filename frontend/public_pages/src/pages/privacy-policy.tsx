/**
 * Privacy policy.
 *
 * Served at /privacy-policy. This file is the one source of the privacy policy: there
 * is no Markdown copy anywhere else. The text was reviewed by the East of
 * England Endoscopy Training Academy (EoEETA), who cleared it for use,
 * and it went live on 20 November 2026.
 *
 * Every version carries a version number and the date it took effect,
 * because acceptance is not recorded per person, so that date is the
 * only record of which version somebody was shown. Any change to the
 * wording is a new version: raise VERSION, set EFFECTIVE, and keep the
 * text it replaces findable in git history under its version number,
 * because the privacy policy promises to send a copy of any earlier version on
 * request.
 */

import PublicDarkBackground from "@/components/background/PublicDarkBackground";
import PublicHeroBackground from "@/components/background/PublicHeroBackground";
import PublicLayout from "@/components/layouts/PublicLayout";
import PublicTitle from "@/components/typography/PublicTitle";
import PublicBodyText from "@/components/typography/PublicBodyText";
import { Container, Stack } from "@mantine/core";
import PublicMantineProvider from "../PublicMantineProvider";
import { Link, List, Section } from "../statementParts";
import "../global-styles";
import { createRoot } from "react-dom/client";

const VERSION = "1.3";

const EFFECTIVE = "3 December 2026";

createRoot(document.getElementById("root")!).render(
  <PublicMantineProvider>
    <PublicLayout>
      <PublicHeroBackground>
        <Container size="lg" py="xl">
          <Stack align="center" gap="md" py="xl">
            <PublicTitle title="Privacy policy" />
            <PublicBodyText justify="centre">
              Version {VERSION}, effective {EFFECTIVE}.
            </PublicBodyText>
          </Stack>
        </Container>
      </PublicHeroBackground>

      <PublicDarkBackground>
        <Container size="md" py="xl">
          <Stack gap="xl" py="xl">
            <Section title="In short">
              <List
                items={[
                  <>
                    Bailey Medics Ltd, trading as Quill Medical, runs this
                    service. We are registered with the UK data protection
                    regulator under reference ZC262758.
                  </>,
                  <>
                    If an organisation such as a training academy or an NHS
                    trust gave you access to Quill Medical, that organisation is
                    responsible for your training records and decides how they
                    are used. We process them on its instructions.
                  </>,
                  <>
                    If you signed up with us directly, we are responsible for
                    your data.
                  </>,
                  <>
                    However you access Quill Medical, we are responsible for
                    your account, for keeping the service secure, for the
                    service emails we send and for your choice about news and
                    updates.
                  </>,
                  <>
                    Your data is held in the United Kingdom, and emails we send
                    you are sent from the United Kingdom. Section 8 sets out the
                    few exceptions, such as email you send to us, and the
                    safeguards that cover them.
                  </>,
                  <>
                    We do not sell your data, we do not show advertising, and we
                    do not use analytics tools or tracking cookies.
                  </>,
                  <>
                    Never put anything about a patient anywhere in Quill
                    Medical.
                  </>,
                ]}
              />
            </Section>
            <Section title="1. Who we are and how to contact us">
              <PublicBodyText>
                1.1 Quill Medical and Let&apos;s Do Digital are both trading
                names of Bailey Medics Ltd, company number 15604352, registered
                in England and Wales at Brooklands Place, Unit 5, Brooklands
                Road, Sale, Cheshire, M33 3SD. Our data protection registration
                reference is ZC262758.
              </PublicBodyText>
              <PublicBodyText>
                1.2 For anything about your personal data, email{" "}
                <Link href="mailto:info@quill-medical.com">
                  info@quill-medical.com
                </Link>{" "}
                or write to the address above.
              </PublicBodyText>
              <PublicBodyText>
                1.3 This policy covers the Quill Medical service at
                quill-medical.com, its public website, and our newsletters,
                including to people who have no Quill Medical account (section
                3.9). Our cookie policy at{" "}
                <Link href="https://quill-medical.com/cookie-policy">
                  https://quill-medical.com/cookie-policy
                </Link>{" "}
                covers the four cookies the service uses.
              </PublicBodyText>
            </Section>
            <Section title="2. Which situation you are in">
              <PublicBodyText>
                2.1 There are two ways to reach Quill Medical, and they change
                who is responsible for your data under the UK General Data
                Protection Regulation (UK GDPR) and the Data Protection Act
                2018.
              </PublicBodyText>
              <PublicBodyText>
                2.2 <strong>If a sponsor gave you access.</strong> A sponsor is
                an organisation that gives you access under an agreement with
                us: a training academy, an NHS trust, a royal college, a medical
                school or an employer. Your sponsor is the controller of your
                training records: your enrolments, the learning videos you
                started, your assessment attempts and answers, and your results
                and certificates, made within its programme. We are its
                processor. That means your sponsor decides why those records
                exist, who at the sponsor sees them, how long they are kept and
                whether they are passed on, and we act on its written
                instructions under the data protection terms of our agreement
                with it. Your sponsor should give you its own privacy notice.
                Please forward requests about your training record to your
                sponsor.
              </PublicBodyText>
              <PublicBodyText>
                2.3 <strong>If you deal with us directly.</strong> If you create
                your own personal account, we are the controller of all of your
                data in Quill Medical, including your training records.
              </PublicBodyText>
              <PublicBodyText>
                2.4{" "}
                <strong>
                  What we are responsible for whatever your situation.
                </strong>{" "}
                Even for a sponsored user, we are the controller of a small
                amount of data that we need in order to run the service at all:
                your account and its security, the service emails we send, your
                choice about news and updates, feedback you send us, and the
                records that show how the service is being used. Sections 3 to 6
                describe these.
              </PublicBodyText>
              <PublicBodyText>
                2.5 You can be in both situations at once, for example if you
                have a direct account and a sponsor later enrols you in its
                programme. Your sponsor is then responsible for the records made
                within its programme, and we are responsible for the rest.
              </PublicBodyText>
            </Section>
            <Section title="3. What we collect, why, and on what legal basis">
              <PublicBodyText>
                For each purpose below we say what we hold, why, the legal basis
                in UK GDPR that allows it, and how long we keep it. Section 7
                gathers the retention periods in one place.
              </PublicBodyText>
              <PublicTitle
                title="3.1 Creating and running your account"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>What</strong> - your username, your full name, your
                    email address, a one-way hash of your password (never the
                    password itself), whether your email address is verified,
                    the organisation and site you belong to, the profession and
                    permissions you have been given, and the module you
                    registered for if you came through a link to one. If you
                    registered by giving your clinical lead&apos;s email
                    address, we use it to find your site.
                  </>,
                  <>
                    <strong>Why</strong> - so you can sign in and use the
                    service, and so we can tell you apart from everybody else.
                  </>,
                  <>
                    <strong>Legal basis</strong> - performing our contract with
                    you (Article 6(1)(b)). If a sponsor gave you the account, we
                    hold these details as its processor as well as for our own
                    purpose of running the service, which is a legitimate
                    interest (Article 6(1)(f)).
                  </>,
                  <>
                    <strong>When it is closed</strong> - we email you once when
                    your account is closed. We will inform you about what
                    happens to your data next, and who to speak to if you think
                    the closure was a mistake. We do not email you if your email
                    address was never confirmed, because it may not be yours. If
                    it is opened again, we email you once more to say so and
                    where your answer about news and updates stands. We send
                    nothing when the account is later deleted.
                  </>,
                  <>
                    <strong>How long</strong> - while your account exists. After
                    it is closed or deactivated, we keep it for two years if you
                    deal with us directly, or for as long as your sponsor keeps
                    its training records about you if a sponsor gave you access;
                    section 4.6 gives each sponsor&apos;s period. Keeping it
                    stops somebody else re-creating a closed account and lets us
                    answer questions about it. Then, once a member of our staff
                    has checked it, we delete it or remove everything that
                    identifies you: your name, your email address, your username
                    and your way of signing in are removed, and what you held in
                    Quill Medical is deleted. Feedback you sent stays, with your
                    account removed from it, until its own period in section 3.6
                    ends.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.2 Keeping the service and your account secure"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>What</strong> - server logs of each request to the
                    service, including your IP address, the page or endpoint
                    requested, the time, and your browser type; your two-factor
                    authentication secret, from when you start to set two-factor
                    up; a token version that lets us end every session when your
                    password changes; and, if a page in Quill Medical fails, a
                    report of the error that your browser sends us, with the
                    page, your browser type and your account. Sign-in attempts
                    from each internet address are counted for a minute so that
                    we can slow down repeated attempts, and the count is not
                    stored. We also keep a record of security events on your
                    account: each sign-in and failed sign-in, each time
                    two-factor is locked after wrong codes, and each change to
                    your password, your email address or two-factor, with the
                    time and whether it succeeded. This record holds no
                    password, no code and no IP address.
                  </>,
                  <>
                    <strong>Why</strong> - to stop unauthorised access, to find
                    and fix faults and attacks, and to show who did what if
                    something goes wrong.
                  </>,
                  <>
                    <strong>Legal basis</strong> - our legitimate interest in
                    network and information security (Article 6(1)(f)), which
                    the law names as an example of a legitimate interest
                    (Article 6(11)).
                  </>,
                  <>
                    <strong>How long</strong> - server logs and error reports
                    for 30 days. The record of security events for two years.
                    Your two-factor secret until you turn two-factor off or your
                    account is deleted.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.3 Service emails"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>What</strong> - your name and email address, and the
                    content of each message: a link to verify your email
                    address, sent again each time you try to sign in before you
                    have used it; resetting or setting your password; an
                    invitation to Quill Medical; a certificate when you pass a
                    module; reminders about modules you are enrolled in; a
                    notice when an assessment you passed is due to be repeated;
                    a notice that we have replied to feedback you sent; and the
                    emails about your account being closed or opened again
                    (section 3.1). If somebody asks to reset the password for an
                    address that has no Quill Medical account, we email that
                    address once to say so, and keep no copy.
                  </>,
                  <>
                    <strong>Why</strong> - the service does not work without
                    them. You cannot opt out of them while you have an account.
                  </>,
                  <>
                    <strong>Legal basis</strong> - performing our contract with
                    you (Article 6(1)(b)).
                  </>,
                  <>
                    <strong>How long</strong> - we do not keep copies of the
                    messages. Amazon Web Services, the company that delivers
                    them, sends them from its London region; see section 5. If
                    an email to your address cannot be delivered, or you report
                    one as spam, Amazon keeps your address on a list so that it
                    is not emailed again; section 8 says where.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.4 Your training records when you deal with us directly"
                size="sm"
                ta="left"
                c="white"
              />
              <PublicBodyText>
                If you have a sponsor, these records are your sponsor&apos;s,
                and section 4 applies instead.
              </PublicBodyText>
              <List
                items={[
                  <>
                    <strong>What</strong> - which modules you are enrolled in,
                    when, and who enrolled you; which learning videos you
                    started, and when; each assessment attempt, when it started
                    and finished, the time limit, each answer you gave and
                    whether it was correct, your score and whether you passed;
                    and certificates.
                  </>,
                  <>
                    <strong>Why</strong> - this is the record of your training
                    that you came to Quill Medical to build. We keep every
                    attempt and every answer, not only your best result, so that
                    the record is complete.
                  </>,
                  <>
                    <strong>Legal basis</strong> - performing our contract with
                    you (Article 6(1)(b)).
                  </>,
                  <>
                    <strong>How long</strong> - while your account exists. Two
                    years after your account is closed we delete these records,
                    unless you ask us to delete them sooner.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.5 News and updates by email"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>What</strong> - your name, your email address, and
                    your current choice about news and updates.
                  </>,
                  <>
                    <strong>Why</strong> - to send you news about Quill Medical,
                    new modules and product updates, and only if you have not
                    said no. When you register we tell you that we will email
                    you news and updates and offer a box to tick if you would
                    rather not. If an administrator created your account for
                    you, we ask the same question when you set your first
                    password. You can change your answer at any time with the
                    &quot;News and updates by email&quot; switch in Settings, or
                    with the unsubscribe link in any newsletter. The change
                    applies straight away.
                  </>,
                  <>
                    <strong>Legal basis</strong> - our legitimate interest in
                    telling people who use Quill Medical about it (Article
                    6(1)(f)), direct marketing being one of the examples the law
                    gives (Article 6(11)), together with the rules on electronic
                    marketing in the Privacy and Electronic Communications
                    Regulations, which we meet by offering you the chance to
                    refuse when we collect your address and in every message.
                  </>,
                  <>
                    <strong>How long</strong> - your current answer for as long
                    as your account exists, and after that on our newsletter
                    list, as described below. The newsletter list is Quill
                    Medical&apos;s own, held in our database, and no copy of it
                    is kept by the company that delivers our email. Each
                    newsletter is sent by Amazon Web Services from its London
                    region; section 5 says more. If any email to you cannot be
                    delivered, or you report one as spam, we switch newsletters
                    off for you before the next one is sent and record that as
                    the reason.
                  </>,
                  <>
                    <strong>If your account is closed</strong> - closing an
                    account does not take you off the newsletter, and does not
                    change your recorded answer, because it is often an
                    administrator who closes it and not you. When your account
                    is closed, if your email address was confirmed and you had
                    given an answer, we move your name, your email address and
                    your answer to the newsletter list in section 3.9, where it
                    is kept apart from your account, and your answer stands,
                    whether or not a sponsor gave you your account. If you want
                    news and updates, they carry on, and the email telling you
                    your account is closed (section 3.1) says how to stop them.
                    If you had said no, we keep your address on that list marked
                    as unsubscribed, so that you are not added again, and send
                    you no newsletters. If you ask us to delete your data, we
                    take you off that list as well.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.6 Feedback you send us"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>What</strong> - your message and the category you
                    chose, the page you were on, the version of Quill Medical
                    you were using, your screen size and browser type, the pages
                    you visited and what you did just before sending it, such as
                    signing in, and any error the page had shown. Your account
                    is attached to the feedback if you were signed in.
                  </>,
                  <>
                    <strong>Why</strong> - to fix problems and improve Quill
                    Medical, and to reply to you.
                  </>,
                  <>
                    <strong>Legal basis</strong> - our legitimate interest in
                    running and improving the service (Article 6(1)(f)).
                  </>,
                  <>
                    <strong>How long</strong> - two years from when you sent it.
                    An operator is emailed when feedback arrives; that email
                    carries a link to the feedback, your username, the category
                    and the page, but never your message. That email is held by
                    Proton, as section 5 explains.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.7 Understanding how the service is used"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>What</strong> - totals worked out from the server
                    logs in section 3.2, such as how many people visited a page.
                    When you open a page in Quill Medical your browser tells us
                    which kind of page it was, with a random number for that
                    visit that is forgotten when you reload or close the tab; it
                    does not say who you are. We do not use an analytics service
                    or tracking cookies for this, and the totals do not identify
                    you.
                  </>,
                  <>
                    <strong>Why</strong> - to see what is used and what is not.
                  </>,
                  <>
                    <strong>Legal basis</strong> - our legitimate interest in
                    improving the service (Article 6(1)(f)).
                  </>,
                  <>
                    <strong>How long</strong> - totals indefinitely, because
                    they identify nobody. The logs they come from for 30 days.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.8 Dealing with requests, complaints and legal obligations"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>What</strong> - correspondence with you about your
                    data or a complaint, and the records we must keep by law,
                    such as tax records if you pay us.
                  </>,
                  <>
                    <strong>Why</strong> - to answer you and to meet our legal
                    obligations.
                  </>,
                  <>
                    <strong>Legal basis</strong> - compliance with a legal
                    obligation (Article 6(1)(c)) and our legitimate interest in
                    handling and evidencing requests and complaints (Article
                    6(1)(f)).
                  </>,
                  <>
                    <strong>How long</strong> - requests and complaints for six
                    years. Tax records for the period HM Revenue and Customs
                    requires.
                  </>,
                ]}
              />
              <PublicTitle
                title="3.9 Our newsletter, if you have no Quill Medical account"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>Who</strong> - people whose Quill Medical account
                    has been closed, as section 3.5 explains, and people who
                    registered for a Let&apos;s Do Digital conference, course or
                    webinar. Let&apos;s Do Digital is the name Bailey Medics Ltd
                    runs these events under, so the company that holds your
                    details has not changed.
                  </>,
                  <>
                    <strong>What</strong> - your email address, your name if you
                    gave one, whether you are subscribed, and when you
                    unsubscribed if you have. We also record which newsletters
                    were sent to you, so that none is sent twice. This list is
                    kept apart from Quill Medical&apos;s accounts: being on it
                    does not give you an account, and you cannot sign in with
                    it.
                  </>,
                  <>
                    <strong>Why</strong> - to send you news from Let&apos;s Do
                    Digital and Quill Medical, which are operating as part of
                    the same legal entity.
                  </>,
                  <>
                    <strong>Legal basis</strong> - our legitimate interest in
                    telling people who came to our events about what we do next
                    (Article 6(1)(f)).
                  </>,
                  <>
                    <strong>How to stop</strong> - the unsubscribe link in any
                    newsletter works without an account or a password and
                    applies straight away. You can also ask us at{" "}
                    <Link href="mailto:info@quill-medical.com">
                      info@quill-medical.com
                    </Link>
                    . If a newsletter to you cannot be delivered, or you report
                    one as spam, we unsubscribe you.
                  </>,
                  <>
                    <strong>How long</strong> - while you are subscribed. If you
                    unsubscribe we keep your address, marked as unsubscribed, so
                    that you are not added again from an old list; ask us and we
                    will delete it altogether. If you later create a Quill
                    Medical account with the same address and verify it, your
                    entry on this list is deleted and section 3.5 applies
                    instead. A refusal you gave on this list is carried to your
                    account.
                  </>,
                ]}
              />
            </Section>
            <Section title="4. Training records held for a sponsor">
              <PublicBodyText>
                4.1 If a sponsor gave you access, your sponsor is the controller
                of your training records made within its programme, as section 2
                explains. This section says what we do with them as its
                processor.
              </PublicBodyText>
              <PublicBodyText>
                4.2 We hold the same records described in section 3.4, for the
                sponsor. We process them only to provide the service to the
                sponsor and to you, and on the sponsor&apos;s written
                instructions. We do not use them for our own purposes, other
                than the security and aggregate-use purposes in sections 3.2 and
                3.7.
              </PublicBodyText>
              <PublicBodyText>
                4.3 Your sponsor decides who at the sponsor may see your
                records. In Quill Medical that is done with permissions: people
                who manage teaching at your sponsor can see which modules you
                are enrolled on and each assessment you finish, when you took
                it, your score and whether you passed. They cannot see the
                answers you gave to individual questions. When you pass a
                module, we email a copy of your certificate once, automatically,
                to the your site&apos;s clinical lead.
              </PublicBodyText>
              <PublicBodyText>
                4.4 Your sponsor decides how long your records are kept. Where a
                sponsor has given us a period, it is set out under that
                sponsor&apos;s name in section 4.6, and we delete the records
                when it ends. Where it has not, we keep them until the sponsor
                tells us otherwise, and its own privacy notice should say how
                long that is. When you leave your sponsor&apos;s programme, your
                sponsor keeps its copy for its own period, and you keep access
                to your account and to what you can download for as long as the
                account is open. When the sponsor&apos;s agreement with us ends,
                we return or delete its records as it instructs, within the
                period its agreement sets, and we can provide you the
                opportunity to download your certificates.
              </PublicBodyText>
              <PublicBodyText>
                4.5 Requests about these records, for a copy, a correction or a
                deletion, go to your sponsor.
              </PublicBodyText>
              <PublicTitle
                title="4.6 What each sponsor has instructed"
                size="sm"
                ta="left"
                c="white"
              />
              <PublicBodyText>
                Where a sponsor&apos;s instructions differ from the rest of this
                policy, they are set out below under that sponsor&apos;s name.
                Everything else in this policy applies to every sponsor alike.
                If your sponsor is not listed, it has given us no instructions
                beyond those in this section, and its own privacy notice is the
                place to look.
              </PublicBodyText>
              <PublicTitle
                title="East of England Endoscopy Training Academy"
                size="sm"
                ta="left"
                c="white"
              />
              <List
                items={[
                  <>
                    <strong>Who it is</strong> - the East of England Endoscopy
                    Training Academy (EoEETA), at Norfolk and Norwich University
                    Hospitals NHS Foundation Trust. It is the controller of the
                    training records you make within its programme.
                  </>,
                  <>
                    <strong>How long your records are kept</strong> - for three
                    and a half years after your account is closed or
                    deactivated. Then, once a member of our staff has checked
                    them, we delete your enrolments, your attempts and your
                    answers.
                  </>,
                  <>
                    <strong>How long a pass lasts</strong> - three years. We
                    email you when a pass is due to be repeated.
                  </>,
                  <>
                    <strong>Reminders</strong> - if you are enrolled on a module
                    and have not finished an attempt, we email you a reminder
                    each week, up to six times.
                  </>,
                  <>
                    <strong>Who is sent your certificate</strong> - you, and
                    EoEETA&apos;s clinical lead.
                  </>,
                ]}
              />
            </Section>
            <Section title="5. Who we share your data with">
              <PublicBodyText>
                5.1 We use three outside companies to run Quill Medical. Each is
                our processor, bound by a contract that meets Article 28 of UK
                GDPR, and each may use your data only to provide its service to
                us.
              </PublicBodyText>
              <List
                items={[
                  <>
                    <strong>Google Cloud</strong> - hosts the service and the
                    database, stores teaching content and files you upload, and
                    holds the server logs and monitoring records described in
                    section 3.2. All of it is in Google&apos;s London region, in
                    the United Kingdom.
                  </>,
                  <>
                    <strong>Amazon Web Services</strong> - delivers our service
                    emails and our newsletters, from its London region, in the
                    United Kingdom. It does not hold the newsletter list. If an
                    email to you bounces because the address does not exist,
                    Amazon may also keep that address, and nothing else, for up
                    to 14 days on a list it shares across its customers, under
                    its UK GDPR data processing terms; section 8 says more.
                  </>,
                  <>
                    <strong>Proton</strong> - provides our own mailboxes, so an
                    email you send to{" "}
                    <Link href="mailto:info@quill-medical.com">
                      info@quill-medical.com
                    </Link>
                    , and our reply, are held by Proton. So is the notice we
                    email ourselves when you send feedback in Quill, which gives
                    your username but not your message. Proton AG is a company
                    in Switzerland. Section 8 explains the safeguard.
                  </>,
                ]}
              />
              <PublicBodyText>
                5.2 If you have a sponsor, your sponsor and the people it
                authorises see your training records as section 4 describes.
              </PublicBodyText>
              <PublicBodyText>
                5.3 We will disclose your data where the law requires it: for
                example under a court order, or to a regulator with a legal
                power to demand it. Where the law allows, we will tell you
                first. We may also disclose it where that is necessary to
                protect somebody&apos;s life or safety.
              </PublicBodyText>
              <PublicBodyText>
                5.4 If Bailey Medics Ltd is sold or merges with another
                organisation, your data may pass to the new owner, who must use
                it only as this policy allows. We would tell you before that
                happened.
              </PublicBodyText>
              <PublicBodyText>
                5.5 We do not sell your data, we do not share it with
                advertisers, and we do not share it with anyone else.
              </PublicBodyText>
            </Section>
            <Section title="6. Sensitive information">
              <PublicBodyText>
                6.1 <strong>Information about patients.</strong> Quill Medical
                is not for patient information, and nothing in it should
                identify a patient. If you put patient-identifiable information
                into Quill Medical despite that, in anything you type or in a
                message to us, we may remove it or ask you to amend it, and if
                you have a sponsor we may tell them. We hold no patient records
                and offer no feature for them.
              </PublicBodyText>
              <PublicBodyText>
                6.2 <strong>Health information about you.</strong> Your training
                records are about what you have learned and been assessed as
                able to do. They are not health data about you, and we do not
                ask you for any. If you choose to tell us something about your
                health, for example when asking for help with an adjustment, we
                use it only for that purpose, with your explicit consent
                (Article 9(2)(a)), and we keep it only as long as the request
                takes. If your sponsor records an adjustment for you, that is
                your sponsor&apos;s record under its own notice.
              </PublicBodyText>
              <PublicBodyText>
                6.3 <strong>Images and video in teaching content.</strong>{" "}
                Content is supplied by the organisation or author responsible
                for the module, which is responsible for removing anything that
                could identify a patient before it reaches Quill Medical. If you
                think something in content identifies a patient, tell us and we
                will remove it while we check.
              </PublicBodyText>
            </Section>
            <Section title="7. How long we keep your data">
              <List
                items={[
                  <>
                    <strong>Your account</strong> - while it exists, then two
                    years after it is closed if you deal with us directly, or as
                    long as your sponsor keeps its training records about you if
                    a sponsor gave you access: three and a half years for the
                    East of England Endoscopy Training Academy.
                  </>,
                  <>
                    <strong>
                      Training records, if you deal with us directly
                    </strong>{" "}
                    - while your account exists, and two years after it is
                    closed, or sooner if you ask.
                  </>,
                  <>
                    <strong>
                      Training records, if a sponsor gave you access
                    </strong>{" "}
                    - as your sponsor instructs: see section 4.4, and your
                    sponsor&apos;s own part of section 4.6. For the East of
                    England Endoscopy Training Academy, three and a half years
                    after your account is closed or deactivated.
                  </>,
                  <>
                    <strong>Server logs and error reports</strong> - 30 days.
                  </>,
                  <>
                    <strong>
                      The record of security events on your account
                    </strong>{" "}
                    - two years.
                  </>,
                  <>
                    <strong>Your answer about news and updates</strong> - while
                    your account exists, and then on our newsletter list until
                    you unsubscribe or ask us to delete it.
                  </>,
                  <>
                    <strong>
                      The newsletter list for people with no account
                    </strong>{" "}
                    - while you are subscribed. A refusal is kept until you ask
                    us to delete it.
                  </>,
                  <>
                    <strong>
                      An address our email could not reach, or that reported it
                      as spam
                    </strong>{" "}
                    - on our account&apos;s list at Amazon until we remove it,
                    and for up to 14 days on the list Amazon shares across its
                    customers.
                  </>,
                  <>
                    <strong>Feedback</strong> - two years.
                  </>,
                  <>
                    <strong>Requests, complaints and correspondence</strong> -
                    six years.
                  </>,
                  <>
                    <strong>Tax and payment records</strong> - the period HM
                    Revenue and Customs requires, currently six years.
                  </>,
                ]}
              />
              <PublicBodyText>
                When a period ends we delete the data or remove everything in it
                that identifies you. For an account, and for training records
                held for a sponsor, a member of our staff checks first, so the
                deletion follows that check rather than happening on the day.
              </PublicBodyText>
              <PublicBodyText>
                Deleting something removes it from the live service at once. A
                copy may remain in our backups for up to 30 days, until they are
                overwritten. We use backups only to restore the service after a
                fault, never to look anything up.
              </PublicBodyText>
            </Section>
            <Section title="8. Where your data is kept and international transfers">
              <PublicBodyText>
                8.1 The service, its database and everything you upload are held
                in Google Cloud&apos;s London region, in the United Kingdom.
              </PublicBodyText>
              <PublicBodyText>
                8.2 Our email provider, Amazon Web Services, sends our email
                from its London region, in the United Kingdom, and we have set
                it up to work nowhere else. Amazon keeps a list for our account,
                in London, of addresses that could not be delivered to or whose
                owner reported an email as spam, so that they are not emailed
                again. There is one exception that we cannot turn off. When an
                email cannot be delivered because the address does not exist,
                Amazon also adds that address to a list it shares across all of
                its email customers, for up to 14 days. It holds the address and
                nothing else. Our contract with Amazon includes its data
                processing terms, with its addendum for UK GDPR, which apply
                wherever Amazon processes personal data for us. Both are
                published at{" "}
                <Link href="https://d1.awsstatic.com/legal/aws-dpa/aws-dpa.pdf">
                  https://d1.awsstatic.com/legal/aws-dpa/aws-dpa.pdf
                </Link>{" "}
                and in Amazon&apos;s service terms at{" "}
                <Link href="https://aws.amazon.com/service-terms/">
                  https://aws.amazon.com/service-terms/
                </Link>
                . We keep patient information out of email by design, and no
                email we send contains any.
              </PublicBodyText>
              <PublicBodyText>
                8.3 Emails you send to us, and the notices we email ourselves
                when you send feedback, are held by our mailbox provider, Proton
                AG, which is in Switzerland. The UK government recognises
                Switzerland as giving adequate protection to personal data, so
                no further safeguard is needed.
              </PublicBodyText>
              <PublicBodyText>
                8.4 We make no other transfer of your data outside the United
                Kingdom.
              </PublicBodyText>
              <PublicBodyText>
                8.5 If you use Quill Medical from outside the United Kingdom,
                your data is still held in the United Kingdom and protected
                under UK law, as this policy describes.
              </PublicBodyText>
            </Section>
            <Section title="9. How we keep your data safe">
              <PublicBodyText>
                9.1 Everything travels between you and Quill Medical over an
                encrypted connection. Passwords are stored only as a one-way
                Argon2 hash: a scrambled form that can check a password you type
                but cannot be turned back into it, so nobody, including us, can
                read your password. Sessions use short-lived tokens in cookies
                that scripts on a page cannot read, and every session ends when
                a password changes. Two-factor authentication is available to
                everyone. Staff see your training records only if their job
                needs it, and only for the organisation they work for.
              </PublicBodyText>
              <PublicBodyText>
                9.2 Google Cloud, which hosts the service, is independently
                certified for information security, including to ISO/IEC 27001.
              </PublicBodyText>
              <PublicBodyText>
                9.3 We keep a record of every breach of personal data, whether
                or not it needs reporting. If a breach of your data could put
                people at risk, we will report it to the regulator within 72
                hours. If it is likely to put you at high risk, we will also
                tell you without undue delay. If you have a sponsor, we tell
                your sponsor straight away, because it decides what to report
                about your training records.
              </PublicBodyText>
            </Section>
            <Section title="10. Your rights">
              <PublicBodyText>
                10.1 Under UK GDPR you can ask us:
              </PublicBodyText>
              <List
                items={[
                  <>
                    for a copy of the personal data we hold about you, and for
                    information about how we use it;
                  </>,
                  <>to correct data that is wrong or incomplete;</>,
                  <>
                    to delete data, where we no longer need it or where you have
                    withdrawn the consent it relied on;
                  </>,
                  <>
                    to restrict what we do with data while a question about it
                    is sorted out;
                  </>,
                  <>
                    for a copy of the data you gave us in a form you can take
                    elsewhere;
                  </>,
                  <>
                    to stop using data where we rely on legitimate interests, if
                    your situation gives you a particular reason, and to stop
                    sending you news and updates at any time, for any reason;
                  </>,
                  <>
                    to be told about any significant decision about you made
                    solely by automated means, to give your view on it, and to
                    have a person review and, if need be, change it. Quill
                    Medical marks assessments automatically, but it makes no
                    such decisions: what follows from a result, such as whether
                    you may practise, is decided by a person at your sponsor.
                  </>,
                ]}
              />
              <PublicBodyText>
                10.2 Where we use your data only because you agreed to it, such
                as health information you tell us about (section 6.2), you can
                change your mind at any time. We then stop, but what we did
                before stays lawful.
              </PublicBodyText>
              <PublicBodyText>
                10.3 To use any of these rights, email{" "}
                <Link href="mailto:info@quill-medical.com">
                  info@quill-medical.com
                </Link>
                . We will answer within one month, or tell you within that month
                if a complex request will take up to two months more. We may ask
                you to confirm who you are, and the month then starts when you
                have. If we need you to make clear what you are asking for, the
                month pauses until you do. For a copy of your data we search
                everywhere it is reasonable and proportionate to look. There is
                no charge unless a request is plainly unfounded or excessive.
              </PublicBodyText>
              <PublicBodyText>
                10.4 If you have a sponsor, rights over your training records
                are exercised against your sponsor, because it is the
                controller. Send the request to your sponsor. Rights over the
                data we hold in our own right, described in section 3, are
                exercised against us.
              </PublicBodyText>
            </Section>
            <Section title="11. Complaints">
              <PublicBodyText>
                11.1 If you are unhappy with how we have handled your data,
                please tell us first at{" "}
                <Link href="mailto:info@quill-medical.com">
                  info@quill-medical.com
                </Link>
                . We will acknowledge your complaint within 30 days, look into
                it, and tell you the outcome without undue delay.
              </PublicBodyText>
              <PublicBodyText>
                11.2 You also have the right to complain to the UK regulator,
                the Information Commission, which replaced the Information
                Commissioner on 30 September 2026 and is still known as the ICO,
                the Information Commission&apos;s Office. Its website,{" "}
                <Link href="https://ico.org.uk">https://ico.org.uk</Link>, says
                how to complain. The regulator may ask whether you have raised
                the matter with us first.
              </PublicBodyText>
            </Section>
            <Section title="12. Cookies">
              <PublicBodyText>
                12.1 Quill Medical uses four cookies, all of them needed for the
                service to work: two that keep you signed in, one that protects
                forms against forgery, and one that lets the content network
                serve you teaching video. We use no cookies for advertising or
                analytics and we do not track you across other websites. Our
                cookie policy at{" "}
                <Link href="https://quill-medical.com/cookie-policy">
                  https://quill-medical.com/cookie-policy
                </Link>{" "}
                describes each one.
              </PublicBodyText>
            </Section>
            <Section title="13. Children">
              <PublicBodyText>
                13.1 Quill Medical is for adults working or training in
                healthcare. You must be 18 or over to have an account, and we do
                not knowingly collect data from anyone younger. If you believe a
                child has an account, tell us and we will close it.
              </PublicBodyText>
            </Section>
            <Section title="14. Changes to this policy">
              <PublicBodyText>
                14.1 We will change this policy when the service, the law or our
                suppliers change. Every version carries a version number and the
                date it took effect. We keep every earlier version and will send
                you a copy if you ask. If a change matters to you, for example a
                new purpose or a new recipient of your data, we will tell you by
                email or within the service before it takes effect.
              </PublicBodyText>
            </Section>
          </Stack>
        </Container>
      </PublicDarkBackground>
    </PublicLayout>
  </PublicMantineProvider>,
);
