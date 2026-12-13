from django.urls import path

from fortunex.modules.masters.api import company_banks, views

urlpatterns = [
    path("countries", views.CountryListView.as_view(), name="masters-countries"),
    path("currencies", views.CurrencyListView.as_view(), name="masters-currencies"),
    path("currencies/<str:code>", views.CurrencyDetailView.as_view(), name="masters-currency"),
    path("exchange-rates", views.ExchangeRateListView.as_view(), name="masters-exchange-rates"),
    path("exchange-rates/<uuid:pk>", views.ExchangeRateDetailView.as_view(), name="masters-exchange-rate"),
    path("parties", views.PartyListView.as_view(), name="masters-parties"),
    path("parties/similar", views.SimilarPartiesView.as_view(), name="masters-parties-similar"),
    path("parties/<uuid:pk>", views.PartyDetailView.as_view(), name="masters-party"),
    path("parties/<uuid:pk>/submit", views.PartySubmitView.as_view(), name="masters-party-submit"),
    path("parties/<uuid:pk>/status", views.PartyStatusView.as_view(), name="masters-party-status"),
    path("parties/<uuid:pk>/merge", views.PartyMergeView.as_view(), name="masters-party-merge"),
    path(
        "parties/<uuid:pk>/factory-profile",
        views.FactoryProfileView.as_view(),
        name="masters-factory-profile",
    ),
    path(
        "parties/<uuid:pk>/supplier-profile",
        views.SupplierProfileView.as_view(),
        name="masters-supplier-profile",
    ),
    path("parties/<uuid:pk>/addresses", views.AddressListView.as_view(), name="masters-addresses"),
    path(
        "parties/<uuid:pk>/addresses/<uuid:item>", views.AddressDetailView.as_view(), name="masters-address"
    ),
    path("parties/<uuid:pk>/contacts", views.ContactListView.as_view(), name="masters-contacts"),
    path("parties/<uuid:pk>/contacts/<uuid:item>", views.ContactDetailView.as_view(), name="masters-contact"),
    path(
        "parties/<uuid:pk>/certifications",
        views.CertificationListView.as_view(),
        name="masters-certifications",
    ),
    path(
        "parties/<uuid:pk>/certifications/<uuid:item>",
        views.CertificationDetailView.as_view(),
        name="masters-certification",
    ),
    path("company-banks", company_banks.CompanyBankAccountListView.as_view(), name="masters-company-banks"),
    path(
        "company-banks/<uuid:pk>",
        company_banks.CompanyBankAccountDetailView.as_view(),
        name="masters-company-bank",
    ),
    path(
        "company-banks/<uuid:pk>/verify",
        company_banks.CompanyBankAccountVerifyView.as_view(),
        name="masters-company-bank-verify",
    ),
    path(
        "company-banks/<uuid:pk>/numbers",
        company_banks.CompanyBankAccountNumbersView.as_view(),
        name="masters-company-bank-numbers",
    ),
    path("seasons", views.SeasonListView.as_view(), name="masters-seasons"),
    path("seasons/<uuid:pk>", views.SeasonDetailView.as_view(), name="masters-season"),
]
